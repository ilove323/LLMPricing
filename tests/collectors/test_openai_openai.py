from datetime import datetime
from pathlib import Path

from llm_pricing.collectors.openai_openai import OpenAIOpenAICollector
from llm_pricing.models import ChannelSource, RunContext


def test_openai_openai_collector_parses_fixture(monkeypatch) -> None:
    html = Path("tests/fixtures/openai_pricing.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        "llm_pricing.collectors.openai_openai.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="OpenAI",
        default_currency="USD",
        channel_name="openai",
        website_url="https://platform.openai.com/docs/pricing",
        collector="openai_openai",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = OpenAIOpenAICollector().collect(source, context)

    assert [record.model_name for record in records] == ["gpt-4.1", "gpt-4.1-mini"]
    assert records[0].input_token_price == 2.0
    assert records[0].output_token_price == 8.0
    assert records[0].traffic_type == "standard"
