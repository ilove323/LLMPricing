from __future__ import annotations

import re

from bs4 import BeautifulSoup

from llm_pricing.browser import render_html
from llm_pricing.collectors.common import clean_text, music_count_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class MurekaMurekaCollector:
    name = "mureka_mureka"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        records = _parse_html(html, source, context)
        if not records:
            records = _parse_html(
                render_html(source.website_url, context.timeout_seconds),
                source,
                context,
            )
        return [record for record in records if _has_price(record)]


def _parse_html(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    text = clean_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    records: list[PriceRecord] = []
    pattern = re.compile(
        r"(?P<condition>Song Generation|BGM Generation|Soundtrack)\s+"
        r"(?P<model>Mureka(?:\s+[A-Za-z0-9-]+)*)\s+"
        r"\$(?P<price>\d+(?:\.\d+)?)\s*/\s*song",
        flags=re.I,
    )
    for match in pattern.finditer(text):
        records.append(
            music_count_record(
                source,
                context,
                model_name=match.group("model"),
                bill_condition=match.group("condition"),
                price=float(match.group("price")),
            )
        )
    records.extend(_section_records(text, source, context))
    return _dedupe(records)


def _section_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    sections = [
        ("Lyrics to song", "Prompt to song", "Lyrics to song", "song"),
        ("Prompt to song", "BGM (Back Ground Music) generation", "Prompt to song", "song"),
        ("BGM Generation", "Soundtrack", "BGM Generation", "BGM"),
    ]
    for start, end, condition, unit in sections:
        segment = _between(text, start, end)
        pattern = re.compile(
            rf"(?P<model>(?:V\d+(?:\.\d+)?|O\d+)(?:\s+(?:V\d+(?:\.\d+)?|O\d+))*)"
            rf"\s+\$\s*(?P<price>\d+(?:\.\d+)?)\s*/\s*{unit}",
            flags=re.I,
        )
        for match in pattern.finditer(segment):
            records.append(
                music_count_record(
                    source,
                    context,
                    model_name=match.group("model"),
                    bill_condition=condition,
                    price=float(match.group("price")),
                )
            )
    return records


def _between(text: str, start_marker: str, end_marker: str) -> str:
    start = text.find(start_marker)
    if start < 0:
        return ""
    end = text.find(end_marker, start + len(start_marker))
    return text[start:end] if end >= 0 else text[start:]


def _dedupe(records: list[PriceRecord]) -> list[PriceRecord]:
    result: list[PriceRecord] = []
    seen: set[tuple[str, str]] = set()
    for record in records:
        key = (record.model_name, record.bill_condition)
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
