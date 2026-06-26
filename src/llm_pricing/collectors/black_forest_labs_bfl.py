from __future__ import annotations

import re

from bs4 import BeautifulSoup

from llm_pricing.collectors.common import clean_text, image_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class BlackForestLabsBFLCollector:
    name = "black_forest_labs_bfl"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        text = clean_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
        records: list[PriceRecord] = []
        records.extend(_visible_text_records(text, source, context))
        records.extend(_embedded_json_records(html, source, context))
        return [record for record in _dedupe(records) if _has_price(record)]


def _visible_text_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    pattern = re.compile(
        r"(?P<model>FLUX(?:\.\d+)?\s+\[[^\]]+\])\s+\$(?P<price>\d+(?:\.\d+)?)"
    )
    records: list[PriceRecord] = []
    for match in pattern.finditer(text):
        records.append(
            image_record(
                source,
                context,
                model_name=match.group("model"),
                price=float(match.group("price")),
            )
        )
    return records


def _embedded_json_records(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    pattern = re.compile(
        r'apiEndpoint\\?":\\?"/v1/(?P<slug>flux-2-[a-z0-9-]+).*?'
        r'first generated megapixel is charged \$(?P<price>\d+(?:\.\d+)?)',
        flags=re.S,
    )
    records: list[PriceRecord] = []
    for match in pattern.finditer(html):
        records.append(
            image_record(
                source,
                context,
                model_name=_model_name(match.group("slug")),
                price=float(match.group("price")),
                bill_condition="首个生成 megapixel",
            )
        )
    return records


def _model_name(slug: str) -> str:
    suffix = slug.removeprefix("flux-2-")
    return f"FLUX.2 [{suffix}]"


def _dedupe(records: list[PriceRecord]) -> list[PriceRecord]:
    result: list[PriceRecord] = []
    seen: set[str] = set()
    for record in records:
        if record.model_name in seen:
            continue
        seen.add(record.model_name)
        result.append(record)
    return result


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
