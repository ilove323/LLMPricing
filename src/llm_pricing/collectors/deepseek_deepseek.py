from __future__ import annotations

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
    if not rows or len(rows[0]) < 2 or rows[0][0].lower() != "model":
        return []

    model_names = rows[0][1:]
    input_prices = _metric_values(rows, "cache miss")
    cache_read_prices = _metric_values(rows, "cache hit")
    output_prices = _metric_values(rows, "output")
    records: list[PriceRecord] = []
    for index, model_name in enumerate(model_names):
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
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


def _metric_values(rows: list[list[str]], marker: str) -> list[float | None]:
    for row in rows:
        if marker in row[0].lower():
            return [parse_price(value) for value in row[1:]]
    return []


def _at(values: list[float | None], index: int) -> float | None:
    return values[index] if index < len(values) else None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
