from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.http import fetch_text
from llm_pricing.models import ChannelSource, PriceRecord, RunContext
from llm_pricing.parsers import parse_optional_price


class AnthropicAnthropicCollector:
    name = "anthropic_anthropic"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        records: list[PriceRecord] = []
        for table in soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(_parse_table(table, source, context))
        return records


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = _rows(table)
    if not rows:
        return []
    header = [_normalize_header(cell) for cell in rows[0]]
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        if _is_cache_table(header, cells):
            records.append(_cache_record(cells, source, context))
        elif _is_legacy_cache_table(header, cells):
            records.append(_legacy_cache_record(cells, source, context))
        elif _is_batch_table(header, cells):
            records.append(_batch_record(cells, source, context))
        elif _is_fast_mode_table(table, header, cells):
            records.extend(_fast_mode_records(cells, source, context))
        elif _is_simple_token_table(header, cells):
            records.append(_simple_record(cells, source, context))
    return records


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _normalize_header(value: str) -> str:
    return value.strip().lower()


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").replace("$$", "$").split())


def _is_cache_table(header: list[str], cells: list[str]) -> bool:
    return (
        header[:6]
        == [
            "model",
            "base input tokens",
            "5m cache writes",
            "1h cache writes",
            "cache hits & refreshes",
            "output tokens",
        ]
        and len(cells) >= 6
    )


def _is_batch_table(header: list[str], cells: list[str]) -> bool:
    return header[:3] == ["model", "batch input", "batch output"] and len(cells) >= 3


def _is_legacy_cache_table(header: list[str], cells: list[str]) -> bool:
    return (
        header[:6] == ["model", "input", "output", "cache write 5m", "cache write 1h", "cache read"]
        and len(cells) >= 6
    )


def _is_simple_token_table(header: list[str], cells: list[str]) -> bool:
    return header[:3] == ["model", "input", "output"] and len(cells) >= 3


def _is_fast_mode_table(table: Tag, header: list[str], cells: list[str]) -> bool:
    return _is_simple_token_table(header, cells) and "fast mode" in _section_heading(table)


def _cache_record(cells: list[str], source: ChannelSource, context: RunContext) -> PriceRecord:
    return _token_record(
        cells[0],
        source,
        context,
        traffic_type="standard",
        input_token_price=parse_optional_price(cells[1]),
        cache_creation_5m_price=parse_optional_price(cells[2]),
        cache_creation_1h_price=parse_optional_price(cells[3]),
        cache_read_price=parse_optional_price(cells[4]),
        output_token_price=parse_optional_price(cells[5]),
    )


def _batch_record(cells: list[str], source: ChannelSource, context: RunContext) -> PriceRecord:
    return _token_record(
        cells[0],
        source,
        context,
        traffic_type="batch",
        input_token_price=parse_optional_price(cells[1]),
        output_token_price=parse_optional_price(cells[2]),
    )


def _legacy_cache_record(
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord:
    return _token_record(
        cells[0],
        source,
        context,
        traffic_type="standard",
        input_token_price=parse_optional_price(cells[1]),
        output_token_price=parse_optional_price(cells[2]),
        cache_creation_5m_price=parse_optional_price(cells[3]),
        cache_creation_1h_price=parse_optional_price(cells[4]),
        cache_read_price=parse_optional_price(cells[5]),
    )


def _simple_record(cells: list[str], source: ChannelSource, context: RunContext) -> PriceRecord:
    return _token_record(
        cells[0],
        source,
        context,
        traffic_type="standard",
        input_token_price=parse_optional_price(cells[1]),
        output_token_price=parse_optional_price(cells[2]),
    )


def _fast_mode_records(
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    return [
        _token_record(
            f"{model_name}-fast",
            source,
            context,
            traffic_type="standard",
            input_token_price=parse_optional_price(cells[1]),
            output_token_price=parse_optional_price(cells[2]),
        )
        for model_name in _split_model_names(cells[0])
    ]


def _split_model_names(model_names: str) -> list[str]:
    return [
        _clean_text(model_name)
        for model_name in re.split(r"\s*/\s*", model_names)
        if _clean_text(model_name)
    ]


def _section_heading(table: Tag) -> str:
    heading = table.find_previous(["h2", "h3", "h4"])
    if not isinstance(heading, Tag):
        return ""
    return _clean_text(heading.get_text(" ", strip=True)).lower()


def _token_record(
    model_name: str,
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
    input_token_price: float | None = None,
    output_token_price: float | None = None,
    cache_read_price: float | None = None,
    cache_creation_5m_price: float | None = None,
    cache_creation_1h_price: float | None = None,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type="多模态",
        bill_type="按输入输出tokens(百万)",
        bill_condition="default",
        traffic_type=traffic_type,
        input_token_price=input_token_price,
        output_token_price=output_token_price,
        cache_read_price=cache_read_price,
        cache_creation_5m_price=cache_creation_5m_price,
        cache_creation_1h_price=cache_creation_1h_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )
