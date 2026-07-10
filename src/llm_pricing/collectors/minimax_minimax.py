from __future__ import annotations

import json
import re
from dataclasses import replace
from urllib.parse import unquote

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, subscription_month_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class MiniMaxMiniMaxCollector:
    name = "minimax_minimax"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        records: list[PriceRecord] = []
        for table in soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(_parse_table(table, source, context))
        has_structured_m3 = any(record.model_name == "MiniMax-M3" for record in records)
        fallback_records = _parse_chinese_paygo_text(
            soup,
            source,
            context,
            include_m3=not has_structured_m3,
        )
        structured_keys = {(record.model_name, record.bill_type) for record in records}
        records.extend(
            record
            for record in fallback_records
            if (record.model_name, record.bill_type) not in structured_keys
        )
        for price_url in source.price_urls:
            extra_html = fetch_text(price_url, context.timeout_seconds)
            extra_source = replace(source, website_url=price_url)
            records.extend(_parse_token_plan_html(extra_html, extra_source, context))
        expanded = _split_combined_model_records(records)
        return _dedupe_records([record for record in expanded if _has_price(record)])


def _parse_token_plan_html(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    data = _next_data(html)
    if not data:
        return []
    faq_answers = (
        data.get("props", {})
        .get("pageProps", {})
        .get("faqAnswers", [])
    )
    if not isinstance(faq_answers, list):
        return []
    records: list[PriceRecord] = []
    for item in faq_answers:
        if not isinstance(item, dict):
            continue
        answer = str(item.get("answer") or "")
        records.extend(_token_plan_subscription_records(answer, source, context))
        credit_record = _token_plan_credit_record(answer, source, context)
        if credit_record is not None:
            records.append(credit_record)
    return _dedupe(records)


def _next_data(html: str) -> dict[str, object]:
    soup = BeautifulSoup(html, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")
    if script is None or script.string is None:
        return {}
    try:
        data = json.loads(script.string)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _token_plan_subscription_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for match in re.finditer(
        r"\|\s*(?P<plan>Plus|Max|Ultra)\s*\|\s*¥(?P<price>\d+(?:\.\d+)?)\s*/\s*月"
        r"\s*\|\s*(?P<usage>[^|\n]+)\|",
        text,
    ):
        records.append(
            subscription_month_record(
                source,
                context,
                model_name=f"Token Plan {match.group('plan')}",
                model_type="多模态",
                price=float(match.group("price")),
                bill_condition=f"典型Agent用量: {clean_text(match.group('usage'))}",
            )
        )
    return records


def _token_plan_credit_record(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord | None:
    match = re.search(r"1,?000\s*积分\s*=\s*¥(?P<price>\d+(?:\.\d+)?)", text)
    if match is None:
        return None
    price = float(match.group("price")) / 1000
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name="Token Plan credits",
        model_type="积分",
        bill_type="按生成消耗积分(个)",
        bill_condition=f"1000积分={match.group('price')}元",
        traffic_type="standard",
        credits_unit_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _dedupe(records: list[PriceRecord]) -> list[PriceRecord]:
    result: list[PriceRecord] = []
    seen: set[tuple[str, str, str]] = set()
    for record in records:
        key = (record.model_name, record.bill_type, record.bill_condition)
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result


def _dedupe_records(records: list[PriceRecord]) -> list[PriceRecord]:
    result: list[PriceRecord] = []
    seen: set[tuple[object, ...]] = set()
    for record in records:
        key = tuple(record.model_dump().items())
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = _rows(table)
    if len(rows) < 2:
        return []
    header = [_clean_text(cell).lower() for cell in rows[0]]
    if _is_chinese_token_table(header):
        return [
            record
            for cells in rows[1:]
            if (record := _chinese_token_record(table, header, cells, source, context))
            is not None
        ]
    chinese_records = _chinese_service_records(header, rows[1:], source, context)
    if chinese_records:
        return chinese_records
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        if _is_token_table(header, cells):
            records.append(_token_record(header, cells, source, context))
        elif _is_character_table(header, cells):
            record = _character_record(header, cells, source, context)
            if record is not None:
                records.append(record)
        elif _is_model_price_table(header, cells):
            record = _model_price_record(cells, source, context)
            if record is not None:
                records.append(record)
    return records


def _chinese_service_records(
    header: list[str],
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    joined = " ".join(header)
    records: list[PriceRecord] = []
    if header[0] == "计费项" and "元/万字符" in joined:
        for cells in rows:
            price = _first_price(_cell(cells, _header_index(header, "单价")))
            if price is None:
                continue
            records.append(
                _record(
                    source,
                    context,
                    model_name=_cell(cells, _header_index(header, "模型")),
                    model_type="音频",
                    bill_type="按输入字符长度(万)",
                    bill_condition=_cell(cells, 0) or "default",
                    char_input_price=price,
                )
            )
        return records
    if header[0] == "计费项" and "元/音色" in joined:
        for cells in rows:
            price = _first_price(_cell(cells, _header_index(header, "单价")))
            if price is None:
                continue
            item = _cell(cells, 0)
            english_name = re.search(r"(?:Voice Design|Voice Cloning)", item, flags=re.I)
            records.append(
                _record(
                    source,
                    context,
                    model_name=english_name.group(0).title() if english_name else item,
                    model_type="音频",
                    bill_type="按音色生成数量(个)",
                    bill_condition=item or "default",
                    call_count_price=price,
                )
            )
        return records
    if header[0] == "模型" and "元/视频" in joined:
        for cells in rows:
            price = _first_price(_cell(cells, _header_index(header, "单价")))
            if price is not None:
                records.append(
                    _record(
                        source,
                        context,
                        model_name=_cell(cells, 0),
                        model_type="视频",
                        bill_type="按视频生成条数(条)",
                        bill_condition=_cell(cells, _header_index(header, "功能")) or "default",
                        video_count_price=price,
                    )
                )
        return records
    if header[0] == "模型" and "元/首" in joined:
        for cells in rows:
            price = _first_price(_cell(cells, _header_index(header, "单价")))
            if price is None:
                continue
            model_name = _cell(cells, 0)
            if model_name == "歌词生成":
                records.append(
                    _record(
                        source,
                        context,
                        model_name=model_name,
                        model_type="音乐",
                        bill_type="按歌词生成数量(首)",
                        bill_condition=_cell(cells, 1) or "default",
                        call_count_price=price,
                    )
                )
            else:
                records.append(
                    _record(
                        source,
                        context,
                        model_name=model_name,
                        model_type="音乐",
                        bill_type="按音乐生成数量(首)",
                        bill_condition=_cell(cells, 1) or "default",
                        music_count_price=price,
                    )
                )
        return records
    if header[0] == "模型" and "元/张" in joined:
        for cells in rows:
            price = _first_price(_cell(cells, _header_index(header, "单价")))
            if price is None:
                continue
            model_names = re.findall(r"image-[A-Za-z0-9.-]+", _cell(cells, 0))
            for model_name in model_names:
                records.append(
                    _record(
                        source,
                        context,
                        model_name=model_name,
                        model_type="生图",
                        bill_type="按图片生成数量(张)",
                        bill_condition=_cell(cells, 1) or "default",
                        image_gen_price=price,
                    )
                )
        return records
    if header[0] in {"模型", "服务端工具"} and "元/次" in joined:
        for cells in rows:
            price = _first_price(_cell(cells, len(header) - 1))
            if price is not None:
                records.append(
                    _record(
                        source,
                        context,
                        model_name=_cell(cells, 0),
                        model_type="多模态",
                        bill_type="按调用次数(次)",
                        bill_condition=_cell(cells, 1) or "default",
                        call_count_price=price,
                    )
                )
        return records
    return []


def _is_chinese_token_table(header: list[str]) -> bool:
    joined = " ".join(header)
    return (
        bool(header)
        and header[0] == "模型"
        and "输入价格" in joined
        and "输出价格" in joined
        and "tokens" in joined
    )


def _chinese_token_record(
    table: Tag,
    header: list[str],
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord | None:
    model_cell = _cell(cells, 0)
    model_match = re.search(r"MiniMax-[A-Za-z0-9.+-]+", model_cell)
    if model_match is None:
        return None
    condition_match = re.search(r"(?:≤|>)\s*\d+[kKmM]\s+输入\s+tokens", model_cell)
    return _record(
        source,
        context,
        model_name=model_match.group(0),
        model_type=_text_model_type(model_match.group(0)),
        bill_type="按输入输出tokens(百万)",
        bill_condition=_human_condition(condition_match.group(0)) if condition_match else "default",
        traffic_type=_table_traffic_type(table),
        input_token_price=_last_price(_cell(cells, _header_index(header, "输入价格"))),
        output_token_price=_last_price(_cell(cells, _header_index(header, "输出价格"))),
        cache_read_price=_last_price(_cell(cells, _header_index(header, "缓存读取"))),
        cache_creation_price=_last_price(_cell(cells, _header_index(header, "缓存写入"))),
    )


def _header_index(header: list[str], marker: str) -> int:
    for index, value in enumerate(header):
        if marker in value:
            return index
    return -1


def _table_traffic_type(table: Tag) -> str:
    panel = table.find_parent(attrs={"role": "tabpanel"})
    if not isinstance(panel, Tag):
        return "standard"
    label = unquote(str(panel.get("aria-labelledby") or ""))
    return "priority" if "优先" in label or "priority" in label.lower() else "standard"


def _text_model_type(model_name: str) -> str:
    return "编码推理" if re.match(r"MiniMax-M[23](?:\b|[.-])", model_name) else "生文"


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _is_token_table(header: list[str], cells: list[str]) -> bool:
    return len(cells) >= 3 and header[:3] == ["model", "input", "output"]


def _is_character_table(header: list[str], cells: list[str]) -> bool:
    return len(cells) >= 3 and header[:3] == ["api", "model", "price"]


def _is_model_price_table(header: list[str], cells: list[str]) -> bool:
    return len(cells) >= 2 and header[:2] == ["model", "price"]


def _token_record(
    header: list[str],
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord:
    cache_read_price: float | None = None
    cache_creation_price: float | None = None
    if "prompt caching read" in header:
        cache_read_price = _last_price(_cell(cells, header.index("prompt caching read")))
    if "prompt caching write" in header:
        cache_creation_price = _last_price(_cell(cells, header.index("prompt caching write")))
    return _record(
        source,
        context,
        model_name=_cell(cells, 0),
        model_type=_text_model_type(_cell(cells, 0)),
        bill_type="按输入输出tokens(百万)",
        bill_condition="default",
        input_token_price=_last_price(_cell(cells, 1)),
        output_token_price=_last_price(_cell(cells, 2)),
        cache_read_price=cache_read_price,
        cache_creation_price=cache_creation_price,
    )


def _character_record(
    header: list[str],
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord | None:
    price_text = _cell(cells, header.index("price"))
    if "character" not in price_text.lower():
        return None
    price = _last_price(price_text)
    if price is None:
        return None
    if re.search(r"/\s*m\s*characters?|per\s+m\s*characters?", price_text, flags=re.IGNORECASE):
        price = price / 100
    return _record(
        source,
        context,
        model_name=_cell(cells, header.index("model")),
        model_type="音频",
        bill_type="按输入字符长度(万)",
        bill_condition=_cell(cells, header.index("api")).lower() or "default",
        char_input_price=price,
    )


def _model_price_record(
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord | None:
    model_name = _cell(cells, 0)
    price_text = _cell(cells, 1)
    price = _first_price(price_text)
    if price is None:
        return None
    lower_model = model_name.lower()
    lower_price = price_text.lower()
    if "per image" in lower_price or lower_model.startswith("image"):
        return _record(
            source,
            context,
            model_name=model_name,
            model_type="生图",
            bill_type="按图片生成数量(张)",
            bill_condition="default",
            image_gen_price=price,
        )
    if "video" in lower_model or "video" in lower_price:
        return _record(
            source,
            context,
            model_name=model_name,
            model_type="视频",
            bill_type="按视频生成条数(条)",
            bill_condition="default",
            video_count_price=price,
        )
    return None


def _parse_chinese_paygo_text(
    soup: BeautifulSoup,
    source: ChannelSource,
    context: RunContext,
    include_m3: bool = True,
) -> list[PriceRecord]:
    text = clean_text(soup.get_text(" ", strip=True))
    records: list[PriceRecord] = []
    if include_m3:
        records.extend(_minimax_m3_records(text, source, context))
    records.extend(_legacy_token_records(text, source, context))
    records.extend(_chinese_char_records(text, source, context))
    records.extend(_chinese_video_records(text, source, context))
    records.extend(_chinese_music_records(text, source, context))
    records.extend(_chinese_image_records(text, source, context))
    records.extend(_chinese_call_count_records(text, source, context))
    return records


def _minimax_m3_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    pattern = re.compile(
        r"MiniMax-M3\s+(?P<condition>≤\s*512k\s+输入\s+tokens|>\s*512k\s+输入\s+tokens\*?)"
        r"\s+永久五折\s+"
        r"(?P<input_original>\d+(?:\.\d+)?)\s+(?P<input>\d+(?:\.\d+)?)\s+"
        r"(?P<output_original>\d+(?:\.\d+)?)\s+(?P<output>\d+(?:\.\d+)?)\s+"
        r"(?P<cache_original>\d+(?:\.\d+)?)\s+(?P<cache>\d+(?:\.\d+)?)"
    )
    records: list[PriceRecord] = []
    for match in pattern.finditer(text):
        prefix = text[: match.start()]
        standard_position = prefix.rfind("标准")
        priority_position = prefix.rfind("优先")
        traffic_type = "priority" if priority_position > standard_position else "standard"
        records.append(
            _record(
                source,
                context,
                model_name="MiniMax-M3",
                model_type="编码推理",
                bill_type="按输入输出tokens(百万)",
                bill_condition=_human_condition(match.group("condition")),
                traffic_type=traffic_type,
                input_token_price=float(match.group("input")),
                output_token_price=float(match.group("output")),
                cache_read_price=float(match.group("cache")),
            )
        )
    return records


def _legacy_token_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "缓存写入 元/百万 tokens", "历史模型")
    if not segment:
        return []
    records: list[PriceRecord] = []
    pattern = re.compile(
        r"(?P<model>MiniMax-[A-Za-z0-9.-]+)\s+"
        r"(?P<input>\d+(?:\.\d+)?)\s+"
        r"(?P<output>\d+(?:\.\d+)?)\s+"
        r"(?P<cache>\d+(?:\.\d+)?)\s+"
        r"(?P<cache_write>\d+(?:\.\d+)?)"
    )
    for match in pattern.finditer(segment):
        records.append(
            _record(
                source,
                context,
                model_name=match.group("model"),
                model_type=_text_model_type(match.group("model")),
                bill_type="按输入输出tokens(百万)",
                bill_condition="default",
                input_token_price=float(match.group("input")),
                output_token_price=float(match.group("output")),
                cache_read_price=float(match.group("cache")),
                cache_creation_price=float(match.group("cache_write")),
            )
        )
    return records


def _chinese_char_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "计费项 模型 接口说明 单价 元/万字符", "注：计费项是字符数")
    if not segment:
        segment = text
    records: list[PriceRecord] = []
    pattern = re.compile(
        r"(?P<model>speech-[A-Za-z0-9.-]+(?:\s*/\s*speech-[A-Za-z0-9.-]+)?)"
        r"(?P<body>.*?)(?=\s(?:同步语音合成|异步长文本语音合成|计费项|"
        r"音色设计|快速复刻|历史模型|注：|$))"
    )
    for match in pattern.finditer(segment):
        price = _last_number(match.group("body"))
        if price is None:
            continue
        records.append(
            _record(
                source,
                context,
                model_name=match.group("model"),
                model_type="音频",
                bill_type="按输入字符长度(万)",
                bill_condition="default",
                char_input_price=price,
            )
        )
    if not records:
        for match in re.finditer(
            r"(?P<model>speech-[A-Za-z0-9.-]+)\s+(?P<price>\d+(?:\.\d+)?)元/百万字符",
            text,
        ):
            records.append(
                _record(
                    source,
                    context,
                    model_name=match.group("model"),
                    model_type="音频",
                    bill_type="按输入字符长度(万)",
                    bill_condition="default",
                    char_input_price=float(match.group("price")) / 100,
                )
            )
    return records


def _chinese_video_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "模型 功能 单价 元/视频", "音乐")
    if not segment:
        segment = text
    records: list[PriceRecord] = []
    for match in re.finditer(
        r"(?P<model>MiniMax-Hailuo-[A-Za-z0-9.-]+)\s+"
        r"(?P<condition>.*?\d+P\s+\d+s)\s+"
        r"(?P<price>\d+(?:\.\d+)?)",
        segment,
    ):
        records.append(
            _record(
                source,
                context,
                model_name=match.group("model"),
                model_type="视频",
                bill_type="按视频生成条数(条)",
                bill_condition=match.group("condition"),
                video_count_price=float(match.group("price")),
            )
        )
    if not records:
        for match in re.finditer(
            r"(?P<model>MiniMax-Hailuo-[A-Za-z0-9.-]+)\s+"
            r"(?P<condition>.*?)\s+(?P<price>\d+(?:\.\d+)?)\s*元/条",
            text,
        ):
            records.append(
                _record(
                    source,
                    context,
                    model_name=match.group("model"),
                    model_type="视频",
                    bill_type="按视频生成条数(条)",
                    bill_condition=match.group("condition") or "default",
                    video_count_price=float(match.group("price")),
                )
            )
    return records


def _chinese_music_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "模型 接口说明 单价 元/首", "图像")
    if not segment:
        segment = text
    records: list[PriceRecord] = []
    for match in re.finditer(
        r"(?P<model>Music-[A-Za-z0-9.+-]+|歌词生成)\s+"
        r".*?\s(?P<price>\d+(?:\.\d+)?)(?:\(限免\))?"
        r"(?=\s(?:Music-|歌词生成|历史模型|图像|$))",
        segment,
    ):
        model_name = match.group("model")
        if model_name == "歌词生成":
            records.append(
                _record(
                    source,
                    context,
                    model_name=model_name,
                    model_type="音乐",
                    bill_type="按歌词生成数量(首)",
                    bill_condition="歌词生成/编辑",
                    call_count_price=float(match.group("price")),
                )
            )
        else:
            records.append(
                _record(
                    source,
                    context,
                    model_name=model_name,
                    model_type="音乐",
                    bill_type="按音乐生成数量(首)",
                    bill_condition="default",
                    music_count_price=float(match.group("price")),
                )
            )
    if not records:
        for match in re.finditer(
            r"(?P<model>Music Generation|Audio Generation|BGM Generation)\s+"
            r"(?P<price>\d+(?:\.\d+)?)\s*元/首",
            text,
        ):
            records.append(
                _record(
                    source,
                    context,
                    model_name=match.group("model"),
                    model_type="音乐",
                    bill_type="按音乐生成数量(首)",
                    bill_condition="default",
                    music_count_price=float(match.group("price")),
                )
            )
    return records


def _chinese_image_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "模型 接口说明 单价 元/张", "MCP")
    if not segment:
        segment = _between(text, "图像", "MCP")
    if not segment:
        segment = text
    records: list[PriceRecord] = []
    for match in re.finditer(
        r"(?P<model>image-[A-Za-z0-9.-]+(?:\s+image-[A-Za-z0-9.-]+)?)"
        r"\s+.*?\s(?P<price>\d+(?:\.\d+)?)(?=\s*(?:元/张|$))",
        segment,
    ):
        records.append(
            _record(
                source,
                context,
                model_name=match.group("model"),
                model_type="生图",
                bill_type="按图片生成数量(张)",
                bill_condition="default",
                image_gen_price=float(match.group("price")),
            )
        )
    if not records:
        for match in re.finditer(
            r"(?P<model>image-[A-Za-z0-9.-]+)\s+(?P<price>\d+(?:\.\d+)?)\s*元/张",
            text,
        ):
            records.append(
                _record(
                    source,
                    context,
                    model_name=match.group("model"),
                    model_type="生图",
                    bill_type="按图片生成数量(张)",
                    bill_condition="default",
                    image_gen_price=float(match.group("price")),
                )
            )
    return records


def _chinese_call_count_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "模型 接口说明 输入价格 元/次", "通过 Token Plan 调用")
    if not segment:
        segment = _between(text, "MCP", "通过 Token Plan 调用")
    if not segment:
        segment = text
    records: list[PriceRecord] = []
    for match in re.finditer(
        r"(?P<model>API-vlm)\s+.*?\s(?P<price>\d+(?:\.\d+)?)(?=\s|$)",
        segment,
    ):
        records.append(
            _record(
                source,
                context,
                model_name=match.group("model"),
                model_type="多模态",
                bill_type="按调用次数(次)",
                bill_condition="MCP视觉接口调用",
                call_count_price=float(match.group("price")),
            )
        )
    return records


def _human_condition(value: str) -> str:
    normalized = clean_text(value.replace("*", ""))
    if normalized.startswith("≤"):
        return "输入tokens<=512k"
    if normalized.startswith(">"):
        return "输入tokens>512k"
    return normalized or "default"


def _between(text: str, start_marker: str, end_marker: str) -> str:
    start = text.find(start_marker)
    if start < 0:
        return ""
    end = text.find(end_marker, start + len(start_marker))
    return text[start:end] if end >= 0 else text[start:]


def _last_number(value: str) -> float | None:
    numbers = re.findall(r"\d+(?:\.\d+)?", value.replace(",", ""))
    return float(numbers[-1]) if numbers else None


def _cell(cells: list[str], index: int) -> str:
    return cells[index] if 0 <= index < len(cells) else ""


def _prices(value: str) -> list[float]:
    return [float(match) for match in re.findall(r"[-+]?\d+(?:\.\d+)?", value.replace(",", ""))]


def _first_price(value: str) -> float | None:
    prices = _prices(value)
    return prices[0] if prices else None


def _last_price(value: str) -> float | None:
    prices = _prices(value)
    return prices[-1] if prices else None


def _record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    model_type: str,
    bill_type: str,
    bill_condition: str,
    traffic_type: str = "standard",
    input_token_price: float | None = None,
    output_token_price: float | None = None,
    cache_read_price: float | None = None,
    cache_creation_price: float | None = None,
    video_count_price: float | None = None,
    image_gen_price: float | None = None,
    char_input_price: float | None = None,
    music_count_price: float | None = None,
    call_count_price: float | None = None,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type=bill_type,
        bill_condition=bill_condition,
        traffic_type=traffic_type,
        input_token_price=input_token_price,
        output_token_price=output_token_price,
        cache_read_price=cache_read_price,
        cache_creation_price=cache_creation_price,
        video_count_price=video_count_price,
        image_gen_price=image_gen_price,
        char_input_price=char_input_price,
        music_count_price=music_count_price,
        call_count_price=call_count_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _split_combined_model_records(records: list[PriceRecord]) -> list[PriceRecord]:
    expanded: list[PriceRecord] = []
    for record in records:
        model_names = [
            name.strip()
            for name in re.split(r"\s*/\s*", record.model_name)
            if name.strip()
        ]
        if len(model_names) <= 1:
            expanded.append(record)
            continue
        expanded.extend(record.model_copy(update={"model_name": name}) for name in model_names)
    return expanded


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
