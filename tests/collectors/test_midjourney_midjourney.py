from datetime import datetime

import pytest

from llm_pricing.collectors.midjourney_midjourney import MidjourneyMidjourneyCollector
from llm_pricing.models import ChannelSource, RunContext


def test_midjourney_collector_parses_subscription_plan_prices(monkeypatch) -> None:
    html = """
<html><body>
Basic Plan $10 / month
Standard Plan $30 / month
Pro Plan $60 / month
Mega Plan $120 / month
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Midjourney",
        default_currency="USD",
        channel_name="midjourney",
        website_url="https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans",
        collector="midjourney_midjourney",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = MidjourneyMidjourneyCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["Basic Plan"].model_type == "生图"
    assert by_model["Basic Plan"].bill_type == "按订阅价格(月)"
    assert by_model["Basic Plan"].subscription_month_price == 10.0
    assert by_model["Mega Plan"].subscription_month_price == 120.0


def test_midjourney_collector_parses_horizontal_plan_table(monkeypatch) -> None:
    html = """
<html><body>
Basic Plan Standard Plan Pro Plan Mega Plan Monthly Price $10 $30 $60 $120
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Midjourney",
        default_currency="USD",
        channel_name="midjourney",
        website_url="https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans",
        collector="midjourney_midjourney",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = MidjourneyMidjourneyCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["Basic Plan"].subscription_month_price == 10.0
    assert by_model["Standard Plan"].subscription_month_price == 30.0
    assert by_model["Pro Plan"].subscription_month_price == 60.0
    assert by_model["Mega Plan"].subscription_month_price == 120.0


def test_midjourney_collector_uses_official_zendesk_api_when_page_is_empty(
    monkeypatch,
) -> None:
    api_url = (
        "https://docs.midjourney.com/api/v2/help_center/en-us/articles/"
        "27870484040333.json"
    )

    def fake_fetch(url: str, timeout_seconds: float) -> str:
        if url == api_url:
            return (
                "{"
                '"article": {'
                '"body": "<p>Basic Plan $10 / month Standard Plan $30 / month '
                'Pro Plan $60 / month Mega Plan $120 / month</p>"'
                "}"
                "}"
            )
        return ""

    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.fetch_text",
        fake_fetch,
    )
    source = ChannelSource(
        vendor_name="Midjourney",
        default_currency="USD",
        channel_name="midjourney",
        website_url="https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans",
        collector="midjourney_midjourney",
        price_urls=(api_url,),
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = MidjourneyMidjourneyCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["Basic Plan"].subscription_month_price == 10.0
    assert by_model["Mega Plan"].subscription_month_price == 120.0
    assert all("静态维护" not in record.bill_condition for record in records)


def test_midjourney_collector_uses_normal_timeout_for_official_api(monkeypatch) -> None:
    api_url = (
        "https://docs.midjourney.com/api/v2/help_center/en-us/articles/"
        "27870484040333.json"
    )
    timeouts: list[float] = []

    def fake_fetch(url: str, timeout_seconds: float) -> str:
        timeouts.append(timeout_seconds)
        return (
            "{"
            '"article": {'
            '"body": "<p>Basic Plan $10 / month Standard Plan $30 / month</p>"'
            "}"
            "}"
        )

    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.fetch_text",
        fake_fetch,
    )
    source = ChannelSource(
        vendor_name="Midjourney",
        default_currency="USD",
        channel_name="midjourney",
        website_url="https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans",
        collector="midjourney_midjourney",
        price_urls=(api_url,),
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    MidjourneyMidjourneyCollector().collect(source, context)

    assert len(timeouts) == 1
    assert 8.0 <= timeouts[0] <= 10.0


def test_midjourney_collector_raises_when_official_pages_have_no_prices(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.fetch_text",
        lambda url, timeout_seconds: "",
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney._curl_fetch_optional",
        lambda url, timeout_seconds: "",
    )
    source = ChannelSource(
        vendor_name="Midjourney",
        default_currency="USD",
        channel_name="midjourney",
        website_url="https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans",
        collector="midjourney_midjourney",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    with pytest.raises(RuntimeError, match="Midjourney"):
        MidjourneyMidjourneyCollector().collect(source, context)


def test_midjourney_collector_uses_curl_for_official_api_when_httpx_fails(
    monkeypatch,
) -> None:
    api_url = (
        "https://docs.midjourney.com/api/v2/help_center/en-us/articles/"
        "27870484040333.json"
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.fetch_text",
        lambda url, timeout_seconds: (_ for _ in ()).throw(TimeoutError()),
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney._curl_fetch_optional",
        lambda url, timeout_seconds: (
            "{"
            '"article": {'
            '"body": "<p>Basic Plan $10 / month Standard Plan $30 / month</p>"'
            "}"
            "}"
        )
        if url == api_url
        else "",
    )
    source = ChannelSource(
        vendor_name="Midjourney",
        default_currency="USD",
        channel_name="midjourney",
        website_url="https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans",
        collector="midjourney_midjourney",
        price_urls=(api_url,),
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = MidjourneyMidjourneyCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["Basic Plan"].subscription_month_price == 10.0
    assert by_model["Standard Plan"].subscription_month_price == 30.0
