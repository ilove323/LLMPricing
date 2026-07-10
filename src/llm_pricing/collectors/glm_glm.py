from __future__ import annotations

import re
from decimal import Decimal
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import (
    clean_text,
    image_record,
    parse_price,
    token_record,
    video_count_record,
)
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class GLMGLMCollector:
    name = "glm_glm"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        records = _parse_html(html, source, context)
        if not records:
            records = _parse_js_pricing_bundle(html, source, context)
        return [record for record in records if _has_price(record)]


def _parse_html(html: str, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[PriceRecord] = []
    for table in soup.find_all("table"):
        if isinstance(table, Tag):
            records.extend(_parse_table(table, source, context))
    records.extend(_parse_visible_text(soup, source, context))
    return records


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = _rows(table)
    if len(rows) < 2:
        return []
    heading = _heading(table).lower()
    header = [cell.lower() for cell in rows[0]]

    if header[:5] == ["model", "input", "cached input", "cached input storage", "output"]:
        model_type = "生文" if "text models" in heading else "多模态"
        return [_token_price_record(row, source, context, model_type) for row in rows[1:]]
    if {"模型", "输入单价", "输出单价"}.issubset(set(rows[0])):
        model_type = "生文" if "文本" in heading else "多模态"
        return [
            _chinese_token_price_record(rows[0], row, source, context, model_type)
            for row in rows[1:]
        ]
    if header[:2] == ["model", "price"] and "image generation models" in heading:
        return _single_price_records(rows[1:], source, context, "image")
    if header[:2] == ["model", "price"] and "video generation models" in heading:
        return _single_price_records(rows[1:], source, context, "video")
    if header[:2] == ["model", "price"] and "audio models" in heading:
        return _audio_records(rows[1:], source, context)
    if rows[0][:2] == ["模型", "价格"] and "图像" in heading:
        return _single_price_records(rows[1:], source, context, "image")
    if rows[0][:2] == ["模型", "价格"] and "视频" in heading:
        return _single_price_records(rows[1:], source, context, "video")
    if rows[0][:2] == ["模型", "价格"] and "音频" in heading:
        return _audio_records(rows[1:], source, context)
    return []


def _token_price_record(
    row: list[str],
    source: ChannelSource,
    context: RunContext,
    model_type: str,
) -> PriceRecord:
    return token_record(
        source,
        context,
        model_name=_cell(row, 0),
        bill_condition="default",
        model_type=model_type,
        input_token_price=parse_price(_cell(row, 1)),
        cache_read_price=parse_price(_cell(row, 2)),
        cache_creation_price=_price_or_free(_cell(row, 3)),
        output_token_price=parse_price(_cell(row, 4)),
    )


def _chinese_token_price_record(
    header: list[str],
    row: list[str],
    source: ChannelSource,
    context: RunContext,
    model_type: str,
) -> PriceRecord:
    return token_record(
        source,
        context,
        model_name=_cell(row, _index(header, "模型")),
        bill_condition="default",
        model_type=model_type,
        input_token_price=parse_price(_cell(row, _index(header, "输入单价"))),
        cache_read_price=parse_price(_cell(row, _index(header, "缓存读取"))),
        cache_creation_price=_price_or_free(
            _cell(row, _index(header, "缓存存储"))
        ),
        output_token_price=parse_price(_cell(row, _index(header, "输出单价"))),
    )


def _single_price_records(
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
    record_type: str,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for row in rows:
        price = parse_price(_cell(row, 1))
        if price is None:
            continue
        if record_type == "image":
            records.append(image_record(source, context, model_name=_cell(row, 0), price=price))
        else:
            records.append(
                video_count_record(source, context, model_name=_cell(row, 0), price=price)
            )
    return records


def _audio_records(
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for row in rows:
        price = _price_before_marker(_cell(row, 1), "/minute")
        if price is not None:
            records.append(
                _record(
                    source,
                    context,
                    model_name=_cell(row, 0),
                    model_type="音频",
                    bill_type="按音频生成时长(分钟)",
                    bill_condition="default",
                    audio_duration_price=price,
                )
            )
    return records


def _price_before_marker(value: str, marker: str) -> float | None:
    marker_index = value.lower().find(marker)
    if marker_index < 0:
        return parse_price(value)
    prices = re.findall(r"[-+]?\d+(?:\.\d+)?", value[:marker_index].replace(",", ""))
    return float(prices[-1]) if prices else None


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _heading(table: Tag) -> str:
    heading = table.find_previous(["h2", "h3", "h4"])
    return clean_text(heading.get_text(" ", strip=True)) if isinstance(heading, Tag) else ""


def _cell(cells: list[str], index: int) -> str:
    return cells[index] if 0 <= index < len(cells) else ""


def _index(header: list[str], name: str) -> int:
    return header.index(name) if name in header else -1


def _record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    model_type: str,
    bill_type: str,
    bill_condition: str,
    audio_duration_price: float | None = None,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type=bill_type,
        bill_condition=bill_condition,
        traffic_type="standard",
        audio_duration_price=audio_duration_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _parse_visible_text(
    soup: BeautifulSoup,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    text = clean_text(soup.get_text(" ", strip=True))
    return [
        *_visible_token_records(text, source, context),
        *_visible_generation_records(text, source, context),
        *_visible_audio_records(text, source, context),
    ]


def _parse_js_pricing_bundle(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for bundle_url in _pricing_bundle_urls(html, source.website_url):
        bundle = fetch_text(bundle_url, context.timeout_seconds)
        records.extend(_parse_js_bundle_text(bundle, source, context))
        if records:
            break
    return _dedupe(records)


def _pricing_bundle_urls(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls: list[str] = []
    for script in soup.find_all("script"):
        if not isinstance(script, Tag):
            continue
        src = script.get("src")
        if not isinstance(src, str) or not src.endswith(".js"):
            continue
        absolute_url = urljoin(base_url, src)
        if "app" in src or "pricing" in src or "chunk" in src:
            urls.append(absolute_url)
    return urls


def _parse_js_bundle_text(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    current_model = ""
    for body in _js_pricing_object_bodies(html):
        model_name = _js_string_field(body, "name") or current_model
        if not model_name.startswith("GLM-"):
            continue
        current_model = model_name
        condition = " ".join(_js_array_values(body, "upDownText")) or "default"
        input_price = parse_price(" ".join(_js_array_values(body, "inPrice")))
        output_price = parse_price(" ".join(_js_array_values(body, "outPrice")))
        cache_read_price = parse_price(" ".join(_js_array_values(body, "hit")))
        cache_creation_price = _price_or_free(_js_string_field(body, "storage"))
        if input_price is None and output_price is None and cache_read_price is None:
            continue
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type="多模态" if "V" in model_name else "生文",
                bill_condition=_visible_condition(condition),
                input_token_price=input_price,
                output_token_price=output_price,
                cache_read_price=cache_read_price,
                cache_creation_price=cache_creation_price,
            )
        )
    return records


def _js_pricing_object_bodies(value: str) -> list[str]:
    pattern = re.compile(
        r"\{(?P<body>[^{}]*?"
        r"upDownText:\[[^\]]*\][^{}]*?"
        r"inPrice:\[[^\]]*\][^{}]*?"
        r"outPrice:\[[^\]]*\][^{}]*?"
        r"hit:\[[^\]]*\][^{}]*?)\}"
    )
    return [match.group("body") for match in pattern.finditer(value)]


def _js_string_field(value: str, field_name: str) -> str:
    match = re.search(rf"{field_name}:\"(?P<value>[^\"]*)\"", value)
    return match.group("value") if match is not None else ""


def _js_array_values(value: str, field_name: str) -> list[str]:
    match = re.search(rf"{field_name}:\[(?P<value>[^\]]*)\]", value)
    return _quoted_values(match.group("value")) if match is not None else []


def _quoted_values(value: str) -> list[str]:
    return re.findall(r"\"([^\"]*)\"", value)


def _visible_token_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    pattern = re.compile(
        r"(?P<model>GLM-[A-Za-z0-9.-]+)(?:\s+新品)?\s+"
        r"(?P<condition>1M|200K|输入长度\s+\[[^\]]+\)(?:\s+输出长度\s+\[[^\]]+\))?)\s+"
        r"(?P<input>\d+(?:\.\d+)?)元\s+"
        r"(?P<output>\d+(?:\.\d+)?)元\s+限时免费\s+"
        r"(?P<cache>\d+(?:\.\d+)?)元"
    )
    for match in pattern.finditer(text):
        model_name = match.group("model")
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type="多模态" if "V" in model_name else "生文",
                bill_condition=_visible_condition(match.group("condition")),
                input_token_price=float(match.group("input")),
                output_token_price=float(match.group("output")),
                cache_read_price=float(match.group("cache")),
                cache_creation_price=0.0,
            )
        )
    return _dedupe(records)


def _visible_generation_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    segment = _between(text, "具备更强中文理解能力的多模态模型", "支持中英文语音")
    pattern = re.compile(
        r"(?P<model>[A-Za-z0-9.-]+)\s+模型\s+[A-Za-z0-9.-]+\s+简介\s+"
        r"(?P<kind>图像生成|视频生成|文生视频|图生视频|首尾帧|参考生视频)"
        r".*?单价\s+(?P<price>\d+(?:\.\d+)?)\s+元\s*/\s*次"
    )
    for match in pattern.finditer(segment):
        kind = match.group("kind")
        price = float(match.group("price"))
        if "图像" in kind:
            records.append(image_record(source, context, match.group("model"), price))
        else:
            records.append(video_count_record(source, context, match.group("model"), price))
    return _dedupe(records)


def _visible_audio_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    tts_match = re.search(
        r"GLM-TTS\s+模型\s+GLM-TTS\s+简介\s+语音生成\s+单价\s+"
        r"(\d+(?:\.\d+)?)元/万字符",
        text,
    )
    if tts_match:
        records.append(
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name="GLM-TTS",
                model_type="音频",
                bill_type="按输入字符长度(万)",
                bill_condition="default",
                traffic_type="standard",
                char_input_price=float(tts_match.group(1)),
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.strftime("%Y-%m-%d"),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        )
    for match in re.finditer(
        r"(?P<model>GLM-Realtime-[A-Za-z]+)\s+模型.*?音频：(?P<audio>\d+(?:\.\d+)?)元/分钟",
        text,
    ):
        records.append(
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name=match.group("model"),
                model_type="音频",
                bill_type="按音频生成时长(分钟)",
                bill_condition="音频",
                traffic_type="standard",
                audio_duration_price=float(match.group("audio")),
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.strftime("%Y-%m-%d"),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        )
    return records


def _visible_condition(value: str) -> str:
    quantity = re.fullmatch(r"(?P<value>\d+(?:\.\d+)?)(?P<unit>[MK])", value, re.I)
    if quantity is not None:
        multiplier = 1_000_000 if quantity.group("unit").upper() == "M" else 1_000
        return f"输入tokens<={_scaled_token_count(quantity.group('value'), multiplier)}"

    range_pattern = re.compile(
        r"(?P<label>输入长度|输出长度)\s*"
        r"\[(?P<lower>\d+(?:\.\d+)?)\s*"
        r"(?:,\s*(?P<upper>\d+(?:\.\d+)?)|\+)\s*\)"
    )

    def replace_range(match: re.Match[str]) -> str:
        label = "输入tokens" if match.group("label") == "输入长度" else "输出tokens"
        lower = _scaled_token_count(match.group("lower"), 1_000)
        upper_value = match.group("upper")
        if upper_value is None:
            return f"{label}>={lower}"
        upper = _scaled_token_count(upper_value, 1_000)
        return f"{label}>={lower}且<{upper}"

    return range_pattern.sub(replace_range, value)


def _scaled_token_count(value: str, multiplier: int) -> str:
    result = Decimal(value) * multiplier
    if result == result.to_integral_value():
        return str(int(result))
    return format(result.normalize(), "f")


def _price_or_free(value: str) -> float | None:
    if "免费" in value or "free" in value.lower():
        return 0.0
    return parse_price(value)


def _between(text: str, start_marker: str, end_marker: str) -> str:
    start = text.find(start_marker)
    if start < 0:
        return ""
    end = text.find(end_marker, start + len(start_marker))
    return text[start:end] if end >= 0 else text[start:]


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


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
