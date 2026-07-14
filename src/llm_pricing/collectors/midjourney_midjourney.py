from __future__ import annotations

import json
import re
import subprocess
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from llm_pricing.collectors.common import clean_text, subscription_month_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class MidjourneyMidjourneyCollector:
    name = "midjourney_midjourney"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        records = _parse_official_api_pages(source, context)
        if not records:
            html = _fetch_optional(source.website_url, context)
            records = _parse_html(html, source, context)
        records = [record for record in records if _has_price(record)]
        if not records:
            raise RuntimeError(
                "Midjourney official pricing pages did not return parseable plan prices"
            )
        return records


def _fetch_optional(url: str, context: RunContext) -> str:
    try:
        return fetch_text(url, context.timeout_seconds)
    except Exception:
        return ""


def _fetch_api_optional(url: str, context: RunContext) -> str:
    try:
        return fetch_text(url, min(context.timeout_seconds, 10.0))
    except Exception:
        return _curl_fetch_optional(url, min(context.timeout_seconds, 20.0))


def _curl_fetch_optional(url: str, timeout_seconds: float) -> str:
    try:
        completed = subprocess.run(
            [
                "curl",
                "-L",
                "--http1.1",
                "--connect-timeout",
                str(min(timeout_seconds, 10.0)),
                "--max-time",
                str(timeout_seconds),
                "-A",
                "Mozilla/5.0",
                "-f",
                "-sS",
                url,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds + 2.0,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return ""
    return completed.stdout if completed.returncode == 0 else ""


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


def _parse_official_api_pages(
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for api_url in _official_api_urls(source):
        payload = _fetch_api_optional(api_url, context)
        records.extend(_parse_api_payload(payload, source, context))
        if records:
            break
    return records


def _official_api_urls(source: ChannelSource) -> list[str]:
    urls = list(source.price_urls)
    match = re.search(r"/articles/(?P<id>\d+)", source.website_url)
    if match is not None:
        article_id = match.group("id")
        urls.append(
            urljoin(
                source.website_url,
                f"/api/v2/help_center/en-us/articles/{article_id}.json",
            )
        )
        urls.append(
            urljoin(
                source.website_url,
                f"/api/v2/help_center/articles/{article_id}.json",
            )
        )
    deduped: list[str] = []
    for url in urls:
        if url and url not in deduped:
            deduped.append(url)
    return deduped


def _parse_api_payload(
    payload: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    if not payload.strip():
        return []
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError:
        return _parse_html(payload, source, context)
    article = parsed.get("article")
    if not isinstance(article, dict):
        return []
    body = article.get("body")
    return _parse_html(str(body), source, context) if body else []


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
