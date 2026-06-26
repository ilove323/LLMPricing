from datetime import datetime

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


def test_midjourney_collector_falls_back_to_official_plan_prices_when_page_is_empty(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.fetch_text",
        lambda url, timeout_seconds: "",
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.midjourney_midjourney.render_html",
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

    records = MidjourneyMidjourneyCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["Basic Plan"].subscription_month_price == 10.0
    assert by_model["Mega Plan"].subscription_month_price == 120.0
