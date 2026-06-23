from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, parse_price, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


def collect_provider(
    source: ChannelSource,
    context: RunContext,
    provider: str,
) -> list[PriceRecord]:
    html = fetch_text(source.website_url, context.timeout_seconds)
    soup = BeautifulSoup(html, "html.parser")
    records: list[PriceRecord] = []
    for table in soup.find_all("table"):
        if isinstance(table, Tag):
            records.extend(_parse_table(table, source, context, provider))
    return [record for record in records if _has_price(record)]


def _parse_table(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
    provider: str,
) -> list[PriceRecord]:
    rows = _rows(table)
    if len(rows) < 2:
        return []
    header = [cell.lower() for cell in rows[0]]
    if provider == "Anthropic" and header[:2] == ["provider", "model name"]:
        return _anthropic_records(rows[1:], source, context)
    if header[0] == f"{provider.lower()} models":
        return _model_table_records(rows[1:], header, source, context)
    return []


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _anthropic_records(
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 5 or cells[0] != "Anthropic":
            continue
        model_name = cells[1]
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                bill_condition=_region_condition(cells[2]),
                input_token_price=parse_price(cells[3]),
                output_token_price=parse_price(cells[4]),
                cache_creation_price=parse_price(cells[7]) if len(cells) > 7 else None,
                cache_read_price=parse_price(cells[8]) if len(cells) > 8 else None,
            )
        )
        if len(cells) > 6:
            records.append(
                token_record(
                    source,
                    context,
                    model_name=model_name,
                    bill_condition=_region_condition(cells[2]),
                    traffic_type="batch",
                    input_token_price=parse_price(cells[5]),
                    output_token_price=parse_price(cells[6]),
                )
            )
    return records


def _model_table_records(
    rows: list[list[str]],
    header: list[str],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 3:
            continue
        records.append(
            token_record(
                source,
                context,
                model_name=cells[0],
                bill_condition="default",
                input_token_price=_value(
                    cells,
                    header,
                    "price per 1m input tokens",
                    "prce per 1m input tokens",
                ),
                cache_read_price=_value(cells, header, "price per 1m cached input tokens"),
                output_token_price=_value(cells, header, "price per 1m output tokens"),
            )
        )
    return records


def _value(cells: list[str], header: list[str], *names: str) -> float | None:
    for name in names:
        if name in header:
            index = header.index(name)
            return parse_price(cells[index]) if index < len(cells) else None
    return None


def _region_condition(value: str) -> str:
    if not value:
        return "default"
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return f"regions_{normalized[:80]}" if normalized else "default"


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
