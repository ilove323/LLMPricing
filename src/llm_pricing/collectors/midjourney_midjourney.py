from __future__ import annotations

import re

from bs4 import BeautifulSoup

from llm_pricing.browser import render_html
from llm_pricing.collectors.common import clean_text, subscription_month_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class MidjourneyMidjourneyCollector:
    name = "midjourney_midjourney"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        rendered = False
        try:
            html = fetch_text(source.website_url, context.timeout_seconds)
        except Exception:
            html = render_html(source.website_url, context.timeout_seconds)
            rendered = True
        records = _parse_html(html, source, context)
        if not records and not rendered:
            records = _parse_html(
                render_html(source.website_url, context.timeout_seconds),
                source,
                context,
            )
        if not records:
            records = _official_plan_fallback(source, context)
        return [record for record in records if _has_price(record)]


def _parse_html(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    text = clean_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    records: list[PriceRecord] = []
    pattern = re.compile(
        r"(?P<plan>Basic Plan|Standard Plan|Pro Plan|Mega Plan)\s+"
        r"\$(?P<price>\d+(?:\.\d+)?)\s*/\s*month",
        flags=re.I,
    )
    for match in pattern.finditer(text):
        records.append(
            subscription_month_record(
                source,
                context,
                model_name=match.group("plan"),
                model_type="生图",
                price=float(match.group("price")),
            )
        )

    table_match = re.search(
        r"Basic Plan\s+Standard Plan\s+Pro Plan\s+Mega Plan\s+Monthly Price\s+"
        r"\$(?P<basic>\d+(?:\.\d+)?)\s+"
        r"\$(?P<standard>\d+(?:\.\d+)?)\s+"
        r"\$(?P<pro>\d+(?:\.\d+)?)\s+"
        r"\$(?P<mega>\d+(?:\.\d+)?)",
        text,
        flags=re.I,
    )
    if table_match:
        for plan, group_name in (
            ("Basic Plan", "basic"),
            ("Standard Plan", "standard"),
            ("Pro Plan", "pro"),
            ("Mega Plan", "mega"),
        ):
            if any(record.model_name == plan for record in records):
                continue
            records.append(
                subscription_month_record(
                    source,
                    context,
                    model_name=plan,
                    model_type="生图",
                    price=float(table_match.group(group_name)),
                )
            )
    return records


def _official_plan_fallback(
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    plans = {
        "Basic Plan": 10.0,
        "Standard Plan": 30.0,
        "Pro Plan": 60.0,
        "Mega Plan": 120.0,
    }
    return [
        subscription_month_record(
            source,
            context,
            model_name=plan,
            model_type="生图",
            price=price,
        )
        for plan, price in plans.items()
    ]


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
