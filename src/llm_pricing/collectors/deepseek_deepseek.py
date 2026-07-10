from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, parse_price, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class DeepSeekDeepSeekCollector:
    name = "deepseek_deepseek"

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
    if not rows or len(rows[0]) < 2 or _normalized_label(rows[0][0]) not in {"model", "模型"}:
        return []

    model_names = [_clean_model_name(model_name) for model_name in rows[0][1:]]
    input_prices = _metric_values(rows, "cache miss", "缓存未命中")
    cache_read_prices = _metric_values(rows, "cache hit", "缓存命中")
    output_prices = _metric_values(rows, "output tokens", "tokens output", "百万tokens输出")
    records: list[PriceRecord] = []
    for index, model_name in enumerate(model_names):
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type="编码推理",
                bill_condition="default",
                input_token_price=_at(input_prices, index),
                cache_read_price=_at(cache_read_prices, index),
                output_token_price=_at(output_prices, index),
            )
        )
    return records


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _metric_values(rows: list[list[str]], *markers: str) -> list[float | None]:
    normalized_markers = [_normalized_label(marker) for marker in markers]
    for row in rows:
        for index, cell in enumerate(row):
            normalized_cell = _normalized_label(cell)
            if any(marker in normalized_cell for marker in normalized_markers):
                return [parse_price(value) for value in row[index + 1 :]]
    return []


def _normalized_label(value: str) -> str:
    return value.lower().replace(" ", "")


def _clean_model_name(value: str) -> str:
    return re.sub(r"\s*\(\d+\)$", "", value).strip()


def _at(values: list[float | None], index: int) -> float | None:
    return values[index] if index < len(values) else None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
