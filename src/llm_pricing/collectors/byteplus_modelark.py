from __future__ import annotations

import re

from llm_pricing.collectors.common import (
    image_record,
    parse_price,
    token_record,
    video_count_record,
)
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class BytePlusModelArkCollector:
    name = "byteplus_modelark"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        records: list[PriceRecord] = []
        for table in _markdown_tables(_normalize(html)):
            records.extend(_parse_markdown_table(table, source, context))
        return [record for record in records if _has_price(record)]


def _normalize(value: str) -> str:
    return (
        value.replace("\\u003Cbr\\u003E", " ")
        .replace("\\u003Cbr\u003E", " ")
        .replace("<br>", " ")
        .replace("\\u002F", "/")
        .replace("\\n", "\n")
        .replace("\\-", "-")
        .replace("\\\\-", "-")
    )


def _markdown_tables(text: str) -> list[list[list[str]]]:
    tables: list[list[list[str]]] = []
    current: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            current.append(stripped)
        elif current:
            tables.append(_parse_table_lines(current))
            current = []
    if current:
        tables.append(_parse_table_lines(current))
    return tables


def _parse_table_lines(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in lines:
        cells = [_clean_cell(cell) for cell in line[1:-1].split("|")]
        if cells and not all(set(cell) <= {"-"} for cell in cells):
            rows.append(cells)
    return rows


def _clean_cell(value: str) -> str:
    value = re.sub(r"\*\*", "", value)
    value = re.sub(r"\\u003C[^>]+\\u003E", " ", value)
    value = re.sub(r"<[^>]+>", " ", value)
    return " ".join(value.replace("\\", "").split())


def _parse_markdown_table(
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    if len(rows) < 2:
        return []
    header = [cell.lower() for cell in rows[0]]
    if _is_token_table(header):
        return _token_records(rows[1:], header, source, context)
    if _is_video_table(header):
        return _video_records(rows[1:], source, context)
    if _is_image_table(header):
        return _image_records(rows[1:], source, context)
    return []


def _is_token_table(header: list[str]) -> bool:
    return header[0] == "model id" and any("input" in cell for cell in header) and any(
        "output" in cell for cell in header
    )


def _is_video_table(header: list[str]) -> bool:
    return header[:3] == ["model id", "online inference", "offline inference"]


def _is_image_table(header: list[str]) -> bool:
    return header[:2] == ["model id", "price (usd / image)"]


def _token_records(
    rows: list[list[str]],
    header: list[str],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    current_model = ""
    traffic_type = "standard" if "cache-storage" in " ".join(header) else "batch"
    for cells in rows:
        if cells[0]:
            current_model = cells[0]
        if not current_model:
            continue
        records.append(
            token_record(
                source,
                context,
                model_name=current_model,
                bill_condition=_condition(cells[1] if len(cells) > 1 else "default"),
                traffic_type=traffic_type,
                input_token_price=_value(cells, header, "input (non-audio)", "input"),
                input_audio_price=_value(cells, header, "input (audio)"),
                cache_creation_price=_value(cells, header, "cache-storage"),
                cache_read_price=_value(
                    cells,
                    header,
                    "cache-hit input (non-audio)",
                    "cache-hit input",
                ),
                output_token_price=_value(cells, header, "output"),
            )
        )
    return records


def _video_records(
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 2:
            continue
        price = parse_price(cells[1])
        if price is not None:
            records.append(video_count_record(source, context, cells[0], price, "online_inference"))
    return records


def _image_records(
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 2:
            continue
        price = parse_price(cells[1])
        if price is not None:
            records.append(image_record(source, context, cells[0], price))
    return records


def _value(cells: list[str], header: list[str], *names: str) -> float | None:
    for name in names:
        index = _header_index(header, name)
        if index is not None:
            return parse_price(cells[index]) if index < len(cells) else None
    return None


def _header_index(header: list[str], name: str) -> int | None:
    for index, value in enumerate(header):
        if name in value:
            return index
    return None


def _condition(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return normalized or "default"


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
