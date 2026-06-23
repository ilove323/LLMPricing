from __future__ import annotations

import json

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class OpenAIAzureFoundryCollector:
    name = "openai_azurefoundry"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        records: list[PriceRecord] = []
        for table in soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(_parse_table(table, source, context))
        return [record for record in records if _has_price(record)]


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = table.find_all("tr")
    if len(rows) < 2:
        return []
    header = [
        clean_text(cell.get_text(" ", strip=True)).lower()
        for cell in rows[0].find_all(["th", "td"])
    ]
    if not header or header[0] != "model":
        return []

    records: list[PriceRecord] = []
    for row in rows[1:]:
        cells = row.find_all(["td", "th"])
        if len(cells) < 2:
            continue
        model_name = clean_text(cells[0].get_text(" ", strip=True))
        for index, cell in enumerate(cells[1:], start=1):
            if index >= len(header):
                continue
            traffic_type = _traffic_type(header[index])
            if traffic_type is None:
                continue
            prices = _prices_from_cell(cell)
            records.append(
                token_record(
                    source,
                    context,
                    model_name=model_name,
                    bill_condition="default",
                    traffic_type=traffic_type,
                    input_token_price=prices.get("input"),
                    cache_read_price=prices.get("cached input"),
                    output_token_price=prices.get("output"),
                )
            )
    return records


def _traffic_type(header: str) -> str | None:
    if "batch" in header:
        return "batch"
    if "priority" in header:
        return "priority"
    if "pricing" in header:
        return "standard"
    return None


def _prices_from_cell(cell: Tag) -> dict[str, float]:
    labels = []
    text = clean_text(cell.get_text(" ", strip=True)).lower()
    for label in ("input", "cached input", "output"):
        if label in text:
            labels.append(label)
    spans = cell.find_all(attrs={"data-amount": True})
    values = [_amount(span.get("data-amount")) for span in spans]
    return {label: value for label, value in zip(labels, values, strict=False) if value is not None}


def _amount(raw: object) -> float | None:
    if not isinstance(raw, str):
        return None
    data = json.loads(raw)
    regional = data.get("regional")
    if not isinstance(regional, dict):
        return None
    for value in regional.values():
        if isinstance(value, int | float):
            return float(value)
    return None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
