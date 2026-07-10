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


def test_anthropic_anthropic_collector_parses_official_pricing_tables(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <thead>
      <tr>
        <th>Model</th><th>Base Input Tokens</th><th>5m Cache Writes</th>
        <th>1h Cache Writes</th><th>Cache Hits & Refreshes</th><th>Output Tokens</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>Claude Sonnet 4.6</td><td>$1.50 / MTok</td><td>$1.875 / MTok</td>
        <td>$3 / MTok</td><td>$0.15 / MTok</td><td>$7.50 / MTok</td>
      </tr>
    </tbody>
  </table>
  <table>
    <thead><tr><th>Model</th><th>Batch input</th><th>Batch output</th></tr></thead>
    <tbody><tr><td>Claude Sonnet 4.6</td><td>$0.75 / MTok</td><td>$3.75 / MTok</td></tr></tbody>
  </table>
</body></html>
"""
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

    standard = next(record for record in records if record.traffic_type == "standard")
    batch = next(record for record in records if record.traffic_type == "batch")
    assert standard.model_name == "Claude Sonnet 4.6"
    assert standard.input_token_price == 1.5
    assert standard.cache_creation_5m_price == 1.875
    assert standard.cache_creation_1h_price == 3.0
    assert standard.cache_read_price == 0.15
    assert standard.output_token_price == 7.5
    assert batch.input_token_price == 0.75
    assert batch.output_token_price == 3.75


def test_anthropic_anthropic_collector_suffixes_fast_mode_models(monkeypatch) -> None:
    html = """
<html><body>
  <h3>Fast mode pricing</h3>
  <table>
    <thead><tr><th>Model</th><th>Input</th><th>Output</th></tr></thead>
    <tbody>
      <tr><td>Claude Opus 4.6 / Claude Opus 4.7</td><td>$30 / MTok</td><td>$150 / MTok</td></tr>
      <tr><td>Claude Opus 4.8</td><td>$10 / MTok</td><td>$50 / MTok</td></tr>
    </tbody>
  </table>
</body></html>
"""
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

    records_by_model = {record.model_name: record for record in records}
    assert set(records_by_model) == {
        "Claude Opus 4.6-fast",
        "Claude Opus 4.7-fast",
        "Claude Opus 4.8-fast",
    }
    assert records_by_model["Claude Opus 4.8-fast"].input_token_price == 10.0
    assert records_by_model["Claude Opus 4.8-fast"].output_token_price == 50.0


def test_anthropic_anthropic_collector_moves_future_start_date_out_of_model_name(
    monkeypatch,
) -> None:
    html = """
<html><body>
  <table>
    <thead><tr><th>Model</th><th>Input</th><th>Output</th></tr></thead>
    <tbody>
      <tr>
        <td>Claude Sonnet 4.6 (starting September 1, 2026)</td>
        <td>$3 / MTok</td><td>$15 / MTok</td>
      </tr>
    </tbody>
  </table>
</body></html>
"""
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
    assert records[0].model_name == "Claude Sonnet 4.6"
    assert records[0].bill_condition == "自2026-09-01起"
    assert records[0].effective_date == "2026-09-01"


def test_anthropic_anthropic_collector_moves_availability_out_of_model_name(
    monkeypatch,
) -> None:
    html = """
<html><body><table>
  <tr><th>Model</th><th>Input</th><th>Output</th></tr>
  <tr>
    <td>Claude Mythos 5 ( limited availability )</td>
    <td>$10 / MTok</td><td>$50 / MTok</td>
  </tr>
</table></body></html>
"""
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
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = AnthropicAnthropicCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].model_name == "Claude Mythos 5"
    assert records[0].bill_condition == "限量开放"
