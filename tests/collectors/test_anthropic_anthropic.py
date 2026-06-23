from datetime import datetime
from pathlib import Path

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.models import ChannelSource, RunContext


def test_anthropic_anthropic_collector_parses_cache_prices(monkeypatch) -> None:
    html = Path("tests/fixtures/anthropic_pricing.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        "llm_pricing.collectors.anthropic_anthropic.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Anthropic",
        default_currency="USD",
        channel_name="anthropic",
        website_url="https://docs.anthropic.com/en/docs/about-claude/pricing",
        collector="anthropic_anthropic",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = AnthropicAnthropicCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].model_name == "claude-sonnet-4-20250514"
    assert records[0].cache_creation_5m_price == 3.75
    assert records[0].cache_creation_1h_price == 6.0
    assert records[0].cache_read_price == 0.3
