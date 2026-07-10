from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import (
    clean_text,
    image_record,
    infer_model_type,
    music_count_record,
    token_record,
)
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class GoogleVertexAICollector:
    name = "google_vertexai"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        records: list[PriceRecord] = []
        for table in soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(_parse_table(table, source, context))
                records.extend(_parse_google_model_table(table, source, context))
        return [record for record in records if _has_price(record)]


def _parse_google_model_table(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    heading = _table_heading(table)
    if heading == "gemma":
        return _gemma_records(table, source, context)
    if heading == "imagen":
        return _imagen_records(table, source, context)
    if heading == "veo":
        return _veo_records(table, source, context)
    if heading == "lyria":
        return _lyria_records(table, source, context)
    if heading == "代理":
        return _agent_records(table, source, context)
    if heading == "了解 ai 应用的嵌入费用":
        return _embedding_records(table, source, context)
    return []


def _table_heading(table: Tag) -> str:
    heading = table.find_previous(["h2", "h3", "h4"])
    return clean_text(heading.get_text(" ", strip=True)).lower() if heading else ""


def _gemma_records(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in _rows(table)[1:]:
        if len(cells) < 2 or not cells[0].startswith("Gemma"):
            continue
        price_text = cells[1]
        records.append(
            token_record(
                source,
                context,
                model_name=cells[0],
                model_type="生文",
                bill_condition="default",
                input_token_price=_labeled_price(price_text, "输入"),
                output_token_price=_labeled_price(price_text, "输出"),
                cache_read_price=_labeled_price(price_text, "缓存命中"),
            )
        )
    return records


def _imagen_records(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    rows = _rows(table)
    if not rows or "价格" not in rows[0]:
        return []
    header = rows[0]
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        model_name = _value(cells, header, "型号")
        price = _dollar_price(_value(cells, header, "价格"))
        if not model_name or price is None:
            continue
        records.append(
            image_record(
                source,
                context,
                model_name=model_name,
                price=price,
                bill_condition=_join_condition(
                    _value(cells, header, "功能"),
                    _value(cells, header, "说明"),
                ),
            )
        )
    return records


def _veo_records(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    rows = _rows_with_rowspans(table)
    if not rows or rows[0][:2] != ["模型", "功能"]:
        return []
    header = rows[0]
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        model_name = _value(cells, header, "模型")
        price = _dollar_price(_value(cells, header, "价格"))
        if not model_name.startswith("Veo") or price is None:
            continue
        condition = _join_condition(
            _value(cells, header, "功能"),
            _value(cells, header, "输出"),
        )
        for resolution in _resolutions(_value(cells, header, "输出分辨率")):
            records.append(
                PriceRecord(
                    vendor_name=source.vendor_name,
                    channel_name=source.channel_name,
                    model_name=f"{model_name} {resolution}",
                    model_type="视频",
                    bill_type="按视频生成时长(秒)",
                    bill_condition=condition,
                    traffic_type="standard",
                    video_duration_price=price,
                    currency=source.default_currency,
                    website_url=source.website_url,
                    effective_date=context.update_time.strftime("%Y-%m-%d"),
                    update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                    is_history=0,
                )
            )
    return records


def _lyria_records(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    rows = _rows(table)
    if not rows or "价格" not in rows[0]:
        return []
    header = rows[0]
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        model_name = _value(cells, header, "模型")
        raw_price = _value(cells, header, "价格")
        price = _dollar_price(raw_price)
        if not model_name.startswith("Lyria") or price is None:
            continue
        condition = _join_condition(
            _value(cells, header, "功能"),
            _value(cells, header, "说明"),
        )
        if re.search(r"每\s*30\s*秒", raw_price):
            records.append(
                PriceRecord(
                    vendor_name=source.vendor_name,
                    channel_name=source.channel_name,
                    model_name=model_name,
                    model_type="音乐",
                    bill_type="按音乐生成时长(30秒)",
                    bill_condition=condition,
                    traffic_type="standard",
                    music_duration_price=price,
                    currency=source.default_currency,
                    website_url=source.website_url,
                    effective_date=context.update_time.strftime("%Y-%m-%d"),
                    update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                    is_history=0,
                )
            )
        else:
            records.append(
                music_count_record(
                    source,
                    context,
                    model_name=model_name,
                    price=price,
                    bill_condition=condition,
                )
            )
    return records


def _agent_records(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    rows = _rows(table)
    if not rows or rows[0][:2] != ["模型", "类型"]:
        return []
    records: list[PriceRecord] = []
    current_model = ""
    values: dict[str, float] = {}

    def append_current() -> None:
        if not current_model or not values:
            return
        records.append(
            token_record(
                source,
                context,
                model_name=current_model,
                model_type="多模态",
                bill_condition="default",
                input_token_price=values.get("input"),
                output_token_price=values.get("output"),
                cache_read_price=values.get("cache"),
            )
        )

    for cells in rows[1:]:
        if cells and cells[0].startswith("Gemini"):
            append_current()
            current_model = cells[0]
            values = {}
            label = cells[1] if len(cells) > 1 else ""
            price_index = 2
            cache_index = 3
        else:
            label = cells[0] if cells else ""
            price_index = 1
            cache_index = 2
        price = _dollar_price(cells[price_index]) if price_index < len(cells) else None
        cache = _dollar_price(cells[cache_index]) if cache_index < len(cells) else None
        if "输入" in label and price is not None:
            values["input"] = price
            if cache is not None:
                values["cache"] = cache
        elif "输出" in label and price is not None:
            values["output"] = price
    append_current()
    return records


def _embedding_records(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    rows = _rows(table)
    if not rows or "每 1,000 个输入 token 的价格" not in rows[0]:
        return []
    header = rows[0]
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        model_name = _value(cells, header, "型号")
        if not model_name.startswith("Gemini"):
            continue
        price_text = _value(cells, header, "每 1,000 个输入 token 的价格")
        condition = _join_condition(f"区域: {_value(cells, header, '区域')}")
        for traffic_type, marker in (("standard", "在线请求"), ("batch", "批量请求")):
            price = _labeled_price(price_text, marker)
            if price is None:
                continue
            records.append(
                token_record(
                    source,
                    context,
                    model_name=model_name,
                    model_type="向量",
                    bill_condition=condition,
                    traffic_type=traffic_type,
                    input_token_price=round(price * 1000, 10),
                )
            )
    return records


def _consume_span(
    spans: dict[int, tuple[str, int]],
    active: set[int],
    values: dict[int, str],
    index: int,
) -> None:
    value, remaining = spans[index]
    values[index] = value
    if remaining == 1:
        del spans[index]
    else:
        spans[index] = (value, remaining - 1)
    active.discard(index)


def _rows_with_rowspans(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    spans: dict[int, tuple[str, int]] = {}
    for html_row in table.find_all("tr"):
        active = set(spans)
        values: dict[int, str] = {}
        column = 0

        for cell in html_row.find_all(["td", "th"], recursive=False):
            while column in active:
                _consume_span(spans, active, values, column)
                column += 1
            text = clean_text(cell.get_text(" ", strip=True))
            colspan = int(cell.get("colspan") or 1)
            rowspan = int(cell.get("rowspan") or 1)
            for offset in range(colspan):
                values[column + offset] = text
                if rowspan > 1:
                    spans[column + offset] = (text, rowspan - 1)
            column += colspan
        for index in sorted(active):
            _consume_span(spans, active, values, index)
        if values:
            rows.append([values.get(index, "") for index in range(max(values) + 1)])
    return rows


def _value(cells: list[str], header: list[str], name: str) -> str:
    index = header.index(name) if name in header else -1
    return cells[index] if 0 <= index < len(cells) else ""


def _labeled_price(value: str, label: str) -> float | None:
    match = re.search(
        rf"{re.escape(label)}[^$]*\$\s*(?P<price>\d+(?:\.\d+)?)",
        value,
    )
    return float(match.group("price")) if match else None


def _dollar_price(value: str) -> float | None:
    match = re.search(r"\$\s*(?P<price>\d+(?:\.\d+)?)", value)
    if match is None:
        match = re.search(r"(?P<price>\d+(?:\.\d+)?)\s*美元", value)
    return float(match.group("price")) if match else None


def _join_condition(*values: str) -> str:
    parts = [value for value in values if value and value != "-"]
    return "; ".join(dict.fromkeys(parts)) or "default"


def _resolutions(value: str) -> list[str]:
    normalized = "4K" if value.strip() == "4000" else value
    resolutions = [part.strip() for part in re.split(r"[、,/]", normalized) if part.strip()]
    return resolutions or ["未标注分辨率"]


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    if _is_modality_reference_table(table):
        return []
    rows = _rows(table)
    if len(rows) < 3 or not _is_gemini_token_table(rows[0]):
        return []

    traffic_type = _traffic_type(table)
    token_records_by_key: dict[tuple[str, str, str], PriceRecord] = {}
    image_records_by_key: dict[tuple[str, str, str], PriceRecord] = {}
    current_model: str | None = None
    for cells in rows[1:]:
        if len(cells) == 1 and cells[0].startswith("Gemini"):
            current_model = cells[0]
            continue
        if current_model is None or len(cells) < 2:
            continue
        label = cells[0]
        for index, value in enumerate(cells[1:], start=2):
            if index >= len(rows[0]):
                continue
            column = _price_column(rows[0][index])
            if column is None:
                continue
            column_traffic_type = column.traffic_type or traffic_type
            for scope, price in _price_variants(value).items():
                condition = _bill_condition(scope, column.condition)
                key = (current_model, condition, column_traffic_type)
                if _is_image_count_label(label):
                    image_records_by_key[key] = _image_price_record(
                        source,
                        context,
                        current_model,
                        condition,
                        column_traffic_type,
                        price,
                    )
                    continue
                token_records_by_key[key] = _merge_token_price(
                    token_records_by_key.get(key),
                    source,
                    context,
                    current_model,
                    condition,
                    column_traffic_type,
                    label,
                    price,
                    is_cache=column.is_cache,
                )
    return [*token_records_by_key.values(), *image_records_by_key.values()]


def _is_gemini_token_table(header: list[str]) -> bool:
    joined = " ".join(header)
    return header[:2] == ["模型", "类型"] and (
        "100 万个 token" in joined or header[2:] == ["价格", "使用 Batch API 的价格"]
    )


def _is_modality_reference_table(table: Tag) -> bool:
    heading = table.find_previous(["h3", "h4"])
    heading_text = clean_text(heading.get_text(" ", strip=True)) if heading else ""
    if "基于模式" in heading_text or "modality" in heading_text.lower():
        return True
    section = table.find_parent("section")
    section_text = clean_text(section.get_text(" ", strip=True)) if section else ""
    return "仅供参考" in section_text and "实际结算将仅基于词元" in section_text


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _traffic_type(table: Tag) -> str:
    heading = table.find_previous(["h3", "h4"])
    text = clean_text(heading.get_text(" ", strip=True)).lower() if heading else ""
    if "优先" in text or "priority" in text:
        return "priority"
    if "灵活" in text or "flex" in text:
        return "flex"
    if "批量" in text or "batch" in text:
        return "batch"
    return "standard"


class _PriceColumn:
    def __init__(
        self,
        condition: str,
        is_cache: bool,
        traffic_type: str | None = None,
    ) -> None:
        self.condition = condition
        self.is_cache = is_cache
        self.traffic_type = traffic_type


def _price_column(header: str) -> _PriceColumn | None:
    is_cache = "缓存" in header
    if ">" in header:
        return _PriceColumn("输入tokens>200k", is_cache)
    if "<" in header or "≤" in header:
        return _PriceColumn("输入tokens<=200k", is_cache)
    if "使用 Batch API" in header or "batch" in header.lower():
        return _PriceColumn("default", is_cache, traffic_type="batch")
    return _PriceColumn("default", is_cache) if header == "价格" else None


def _price_variants(value: str) -> dict[str, float]:
    normalized = value.replace(",", "")
    scoped_matches = re.findall(
        r"(?:\$\s*)?([-+]?\d+(?:\.\d+)?)\s*(?:美元)?\s*（([^）]+)）",
        normalized,
    )
    variants: dict[str, float] = {}
    for amount, raw_scope in scoped_matches:
        scope = _scope(raw_scope)
        if scope is not None and scope not in variants:
            variants[scope] = float(amount)
    if variants:
        return variants

    match = re.search(r"(?:\$\s*)?([-+]?\d+(?:\.\d+)?)\s*(?:美元)?", normalized)
    return {"default": float(match.group(1))} if match else {}


def _scope(value: str) -> str | None:
    if "非全球" in value:
        return "非全球"
    if "全球" in value:
        return "全球"
    return None


def _bill_condition(scope: str, condition: str) -> str:
    parts = [
        part
        for part in (scope if scope != "default" else "", condition)
        if part and part != "default"
    ]
    return "; ".join(parts) or "default"


def _merge_token_price(
    record: PriceRecord | None,
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    bill_condition: str,
    traffic_type: str,
    label: str,
    price: float,
    is_cache: bool = False,
) -> PriceRecord:
    values = {} if record is None else record.model_dump()
    if record is None:
        values = token_record(
            source,
            context,
            model_name=model_name,
            model_type=infer_model_type(model_name),
            bill_condition=bill_condition,
            traffic_type=traffic_type,
        ).model_dump()

    normalized_label = label.lower()
    if is_cache:
        values["cache_read_price"] = price
    elif label.startswith("音频输入") or "输入音频" in label:
        values["input_audio_price"] = price
    elif label.startswith("输入") or "输入 token" in label or "input token" in normalized_label:
        values["input_token_price"] = price
    elif "输出" in label or "output" in normalized_label:
        values["output_token_price"] = price
    return PriceRecord(**values)


def _is_image_count_label(label: str) -> bool:
    normalized = label.lower()
    return (
        "每张" in label
        or "per image" in normalized
        or "image generation" in normalized
    )


def _image_price_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    bill_condition: str,
    traffic_type: str,
    price: float,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type="生图",
        bill_type="按图片生成数量(张)",
        bill_condition=bill_condition,
        traffic_type=traffic_type,
        image_gen_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
