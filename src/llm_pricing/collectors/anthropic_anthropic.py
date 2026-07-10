from __future__ import annotations

import re
from datetime import datetime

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
    records: list[PriceRecord] = []
    for raw_model_name in _split_model_names(cells[0]):
        model_name, bill_condition, effective_date = _model_metadata(raw_model_name, context)
        records.append(
            _token_record(
                f"{model_name}-fast",
                source,
                context,
                traffic_type="standard",
                bill_condition=bill_condition,
                effective_date=effective_date,
                input_token_price=parse_optional_price(cells[1]),
                output_token_price=parse_optional_price(cells[2]),
            )
        )
    return records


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
    bill_condition: str = "default",
    effective_date: str | None = None,
    input_token_price: float | None = None,
    output_token_price: float | None = None,
    cache_read_price: float | None = None,
    cache_creation_5m_price: float | None = None,
    cache_creation_1h_price: float | None = None,
) -> PriceRecord:
    normalized_model_name, metadata_condition, metadata_effective_date = _model_metadata(
        model_name,
        context,
    )
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=normalized_model_name,
        model_type="多模态",
        bill_type="按输入输出tokens(百万)",
        bill_condition=_combine_conditions(bill_condition, metadata_condition),
        traffic_type=traffic_type,
        input_token_price=input_token_price,
        output_token_price=output_token_price,
        cache_read_price=cache_read_price,
        cache_creation_5m_price=cache_creation_5m_price,
        cache_creation_1h_price=cache_creation_1h_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=effective_date or metadata_effective_date,
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _model_metadata(model_name: str, context: RunContext) -> tuple[str, str, str]:
    effective_date = context.update_time.strftime("%Y-%m-%d")
    bill_conditions: list[str] = []

    def replace_note(match: re.Match[str]) -> str:
        nonlocal effective_date
        note = _clean_text(match.group("note"))
        parsed_condition, parsed_effective_date = _condition_from_note(note)
        if parsed_condition:
            bill_conditions.append(parsed_condition)
        if parsed_effective_date:
            effective_date = parsed_effective_date
        return "" if parsed_condition or parsed_effective_date else match.group(0)

    normalized = re.sub(r"\s*\((?P<note>[^)]*)\)", replace_note, model_name)

    def replace_inline(match: re.Match[str]) -> str:
        nonlocal effective_date
        note = _clean_text(match.group("note"))
        parsed_condition, parsed_effective_date = _condition_from_note(note)
        if parsed_condition:
            bill_conditions.append(parsed_condition)
        if parsed_effective_date:
            effective_date = parsed_effective_date
        return ""

    normalized = re.sub(
        r"\s+(?P<note>(?:starting|through)\s+[A-Za-z]+\s+\d{1,2},\s+\d{4})",
        replace_inline,
        normalized,
        flags=re.I,
    )
    return (
        _clean_text(normalized),
        "; ".join(dict.fromkeys(bill_conditions)) or "default",
        effective_date,
    )


def _condition_from_note(note: str) -> tuple[str, str | None]:
    lowered = note.lower()
    start_match = re.search(r"starting\s+(?P<date>[A-Za-z]+\s+\d{1,2},\s+\d{4})", note, re.I)
    if start_match is not None:
        date = _parse_english_date(start_match.group("date"))
        return (f"自{date}起", date) if date is not None else ("", None)

    through_match = re.search(r"through\s+(?P<date>[A-Za-z]+\s+\d{1,2},\s+\d{4})", note, re.I)
    if through_match is not None:
        date = _parse_english_date(through_match.group("date"))
        return (f"截至{date}", None) if date is not None else ("", None)

    if "deprecated" in lowered:
        return "已弃用", None
    if "retired" in lowered:
        return "已下线", None
    if "limited availability" in lowered:
        return "限量开放", None
    return "", None


def _parse_english_date(value: str) -> str | None:
    try:
        return datetime.strptime(value, "%B %d, %Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _combine_conditions(primary: str, secondary: str) -> str:
    parts = [part for part in (primary, secondary) if part and part != "default"]
    return "; ".join(parts) or "default"
