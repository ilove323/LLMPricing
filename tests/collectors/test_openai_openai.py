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


def test_openai_openai_collector_parses_official_pricing_tables(monkeypatch) -> None:
    html = """
<html><body>
  <div data-content-switcher-pane="true" data-value="standard">
    <table>
      <thead>
        <tr><th></th><th colspan="3">Short context</th><th colspan="3">Long context</th></tr>
        <tr>
          <th>Model</th><th>Input</th><th>Cached input</th><th>Output</th>
          <th>Input</th><th>Cached input</th><th>Output</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>gpt-5.5</td><td>$5.00</td><td>$0.50</td><td>$30.00</td>
          <td>$10.00</td><td>$1.00</td><td>$45.00</td>
        </tr>
        <tr>
          <td>gpt-5.4-mini</td><td>$0.25</td><td>$0.025</td><td>$2.00</td>
          <td>-</td><td>-</td><td>-</td>
        </tr>
      </tbody>
    </table>
  </div>
  <div data-content-switcher-pane="true" data-value="batch">
    <table>
      <thead>
        <tr>
          <th>Model</th><th>Size</th><th>Portrait</th>
          <th>Landscape</th><th>Price per second</th>
        </tr>
      </thead>
      <tbody><tr><td>sora-2</td><td>720p</td><td>720x1280</td><td>1280x720</td><td>$0.05</td></tr></tbody>
    </table>
  </div>
</body></html>
"""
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

    short_record = next(record for record in records if record.bill_condition == "短上下文")
    long_record = next(record for record in records if record.bill_condition == "长上下文")
    video_record = next(record for record in records if record.model_name == "sora-2 720p")
    assert short_record.model_name == "gpt-5.5"
    assert short_record.input_token_price == 5.0
    assert short_record.cache_read_price == 0.5
    assert long_record.output_token_price == 45.0
    assert not any(
        record.model_name == "gpt-5.4-mini" and record.bill_condition == "长上下文"
        for record in records
    )
    assert video_record.traffic_type == "batch"
    assert video_record.video_duration_price == 0.05


def test_openai_openai_collector_preserves_per_minute_audio_pricing(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <thead>
      <tr>
        <th>Model</th><th>Modality</th><th>Input</th>
        <th>Cached input</th><th>Output / cost</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>gpt-realtime-translate</td><td>Audio</td>
        <td>-</td><td>-</td><td>$0.034 / minute</td>
      </tr>
    </tbody>
  </table>
</body></html>
"""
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

    assert len(records) == 1
    assert records[0].model_name == "gpt-realtime-translate Audio"
    assert records[0].bill_type == "按音频生成时长(分钟)"
    assert records[0].audio_duration_price == 0.034


def test_openai_openai_collector_reuses_video_model_for_rowspan_sizes(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <thead>
      <tr>
        <th>Model</th><th>Size</th><th>Portrait</th>
        <th>Landscape</th><th>Price per second</th>
      </tr>
    </thead>
    <tbody>
      <tr><td>sora-2</td><td>720p</td><td>720x1280</td><td>1280x720</td><td>$0.10</td></tr>
      <tr><td>sora-2-pro</td><td>720p</td><td>720x1280</td><td>1280x720</td><td>$0.30</td></tr>
      <tr><td>1024p</td><td>1024x1792</td><td>1792x1024</td><td>$0.50</td></tr>
      <tr><td>1080p</td><td>1080x1920</td><td>1920x1080</td><td>$0.70</td></tr>
    </tbody>
  </table>
</body></html>
"""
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

    records_by_model = {record.model_name: record for record in records}
    assert records_by_model["sora-2 720p"].video_duration_price == 0.10
    assert records_by_model["sora-2-pro 720p"].video_duration_price == 0.30
    assert records_by_model["sora-2-pro 1024p"].video_duration_price == 0.50
    assert records_by_model["sora-2-pro 1080p"].video_duration_price == 0.70
