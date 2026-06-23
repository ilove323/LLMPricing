from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, token_record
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
        return [record for record in records if _has_price(record)]


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = _rows(table)
    if len(rows) < 3 or not _is_gemini_token_table(rows[0]):
        return []

    traffic_type = _traffic_type(table)
    records_by_key: dict[tuple[str, str, str], PriceRecord] = {}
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
                condition = (
                    column.condition
                    if scope == "default"
                    else f"{scope}_{column.condition}"
                )
                key = (current_model, condition, column_traffic_type)
                records_by_key[key] = _merge_price(
                    records_by_key.get(key),
                    source,
                    context,
                    current_model,
                    condition,
                    column_traffic_type,
                    label,
                    price,
                    is_cache=column.is_cache,
                )
    return list(records_by_key.values())


def _is_gemini_token_table(header: list[str]) -> bool:
    joined = " ".join(header)
    return header[:2] == ["模型", "类型"] and (
        "100 万个 token" in joined or header[2:] == ["价格", "使用 Batch API 的价格"]
    )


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
    if "批量" in text or "batch" in text or "灵活" in text or "flex" in text:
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
        return _PriceColumn("gt_200k_input_tokens", is_cache)
    if "<" in header or "≤" in header:
        return _PriceColumn("le_200k_input_tokens", is_cache)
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
        return "non_global"
    if "全球" in value:
        return "global"
    return None


def _merge_price(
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


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
