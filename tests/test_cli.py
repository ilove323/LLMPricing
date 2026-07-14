from pathlib import Path
from threading import Barrier

from typer.testing import CliRunner

from llm_pricing.cli import app
from llm_pricing.export import export_excel, load_excel_records
from llm_pricing.models import ChannelSource, PriceRecord, RunContext


def test_cli_help_displays_collect_command() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "collect" in result.stdout


def test_collect_command_writes_excel(monkeypatch, tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
""",
        encoding="utf-8",
    )
    output_path = tmp_path / "pricing.xlsx"
    html = """
<html><body><table id="pricing">
  <tr><th>Model</th><th>Input</th><th>Output</th></tr>
  <tr><td>gpt-4.1</td><td>$2 / 1M tokens</td><td>$8 / 1M tokens</td></tr>
</table></body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.openai_openai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    runner = CliRunner()
    result = runner.invoke(
        app,
        ["collect", "--config", str(config_path), "--output", str(output_path)],
    )

    assert result.exit_code == 0
    assert output_path.exists()
    assert str(output_path) in result.stdout
    assert "collecting: OpenAI/openai" in result.stdout
    assert "collected: OpenAI/openai 1 records" in result.stdout


def test_collect_command_uses_previous_excel_for_history(monkeypatch, tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
""",
        encoding="utf-8",
    )
    previous_path = tmp_path / "previous.xlsx"
    export_excel(
        [
            PriceRecord(
                vendor_name="OpenAI",
                channel_name="openai",
                model_name="gpt-4.1",
                model_type="多模态",
                bill_type="按输入输出tokens(百万)",
                bill_condition="default",
                traffic_type="standard",
                input_token_price=1.0,
                output_token_price=4.0,
                currency="USD",
                website_url="https://platform.openai.com/docs/pricing",
                effective_date="2026-06-22",
                update_time="2026-06-22 09:00:00",
                is_history=0,
            )
        ],
        previous_path,
    )
    output_path = tmp_path / "pricing.xlsx"
    html = """
<html><body><table id="pricing">
  <tr><th>Model</th><th>Input</th><th>Output</th></tr>
  <tr><td>gpt-4.1</td><td>$2 / 1M tokens</td><td>$8 / 1M tokens</td></tr>
</table></body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.openai_openai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    result = CliRunner().invoke(
        app,
        [
            "collect",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
            "--previous-excel",
            str(previous_path),
        ],
    )

    assert result.exit_code == 0
    records = load_excel_records(output_path)
    history_values = [record.is_history for record in records]
    input_prices = [record.input_token_price for record in records]
    assert history_values == [1, 0]
    assert input_prices == [1.0, 2.0]


def test_collect_command_collects_channels_concurrently_by_default(
    monkeypatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
  - vendor_name: Anthropic
    default_currency: USD
    channels:
      - channel_name: anthropic
        website_url: https://www.anthropic.com/pricing
        collector: anthropic_anthropic
        enabled: true
  - vendor_name: Google
    default_currency: USD
    channels:
      - channel_name: google
        website_url: https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn
        collector: google_google
        enabled: true
  - vendor_name: MiniMax
    default_currency: CNY
    channels:
      - channel_name: minimax
        website_url: https://www.minimaxi.com/price
        collector: minimax_minimax
        enabled: true
  - vendor_name: DeepSeek
    default_currency: CNY
    channels:
      - channel_name: deepseek
        website_url: https://api-docs.deepseek.com/quick_start/pricing
        collector: deepseek_deepseek
        enabled: true
  - vendor_name: volcengine
    default_currency: CNY
    channels:
      - channel_name: volcengine_1
        website_url: https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd
        collector: volcengine_volcengine
        enabled: true
      - channel_name: volcengine_2
        website_url: https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd
        collector: volcengine_volcengine
        enabled: true
      - channel_name: volcengine_3
        website_url: https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd
        collector: volcengine_volcengine
        enabled: true
      - channel_name: volcengine_4
        website_url: https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd
        collector: volcengine_volcengine
        enabled: true
      - channel_name: volcengine_5
        website_url: https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd
        collector: volcengine_volcengine
        enabled: true
""",
        encoding="utf-8",
    )
    output_path = tmp_path / "pricing.xlsx"
    barrier = Barrier(10)

    def collect_waiting_at_barrier(
        self: object,
        source: ChannelSource,
        context: RunContext,
    ) -> list[PriceRecord]:
        barrier.wait(timeout=1)
        return [
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name=f"{source.channel_name}-model",
                model_type="多模态",
                bill_type="按输入输出tokens(百万)",
                input_token_price=1.0,
                output_token_price=2.0,
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.date().isoformat(),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        ]

    for target in (
        "llm_pricing.collectors.openai_openai.OpenAIOpenAICollector.collect",
        "llm_pricing.collectors.anthropic_anthropic.AnthropicAnthropicCollector.collect",
        "llm_pricing.collectors.google_google.GoogleGoogleCollector.collect",
        "llm_pricing.collectors.minimax_minimax.MiniMaxMiniMaxCollector.collect",
        "llm_pricing.collectors.deepseek_deepseek.DeepSeekDeepSeekCollector.collect",
        "llm_pricing.collectors.volcengine_volcengine.VolcengineVolcengineCollector.collect",
    ):
        monkeypatch.setattr(target, collect_waiting_at_barrier)

    result = CliRunner().invoke(
        app,
        ["collect", "--config", str(config_path), "--output", str(output_path)],
    )

    assert result.exit_code == 0
    records = load_excel_records(output_path)
    assert len(records) == 10


def test_collect_command_does_not_export_partial_results_by_default(
    monkeypatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
""",
        encoding="utf-8",
    )
    output_path = tmp_path / "pricing.xlsx"

    def raise_error(self: object, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        raise RuntimeError("pricing page changed")

    monkeypatch.setattr(
        "llm_pricing.collectors.openai_openai.OpenAIOpenAICollector.collect",
        raise_error,
    )

    result = CliRunner().invoke(
        app,
        ["collect", "--config", str(config_path), "--output", str(output_path)],
    )

    assert result.exit_code == 1
    assert "failed: OpenAI/openai: pricing page changed" in result.stderr
    assert not output_path.exists()


def test_collect_command_treats_empty_enabled_source_as_failure(
    monkeypatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
""",
        encoding="utf-8",
    )
    output_path = tmp_path / "pricing.xlsx"
    monkeypatch.setattr(
        "llm_pricing.collectors.openai_openai.OpenAIOpenAICollector.collect",
        lambda self, source, context: [],
    )

    result = CliRunner().invoke(
        app,
        ["collect", "--config", str(config_path), "--output", str(output_path)],
    )

    assert result.exit_code == 1
    assert "OpenAI/openai: collector returned no pricing records" in result.stderr
    assert not output_path.exists()


def test_collect_command_retries_one_transient_empty_source(
    monkeypatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
""",
        encoding="utf-8",
    )
    output_path = tmp_path / "pricing.xlsx"
    attempts = 0

    def collect_empty_then_success(
        self: object,
        source: ChannelSource,
        context: RunContext,
    ) -> list[PriceRecord]:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return []
        return [
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name="gpt-4.1",
                model_type="多模态",
                bill_type="按输入输出tokens(百万)",
                input_token_price=1.0,
                output_token_price=2.0,
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.date().isoformat(),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        ]

    monkeypatch.setattr(
        "llm_pricing.collectors.openai_openai.OpenAIOpenAICollector.collect",
        collect_empty_then_success,
    )

    result = CliRunner().invoke(
        app,
        ["collect", "--config", str(config_path), "--output", str(output_path)],
    )

    assert result.exit_code == 0
    assert attempts == 2
    assert output_path.exists()


def test_collect_command_can_export_partial_results_when_explicitly_allowed(
    monkeypatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
  - vendor_name: Anthropic
    default_currency: USD
    channels:
      - channel_name: anthropic
        website_url: https://docs.anthropic.com/en/docs/about-claude/pricing
        collector: anthropic_anthropic
        enabled: true
""",
        encoding="utf-8",
    )
    output_path = tmp_path / "pricing.xlsx"

    def collect_openai(
        self: object,
        source: ChannelSource,
        context: RunContext,
    ) -> list[PriceRecord]:
        return [
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name="gpt-4.1",
                model_type="多模态",
                bill_type="按输入输出tokens(百万)",
                input_token_price=1.0,
                output_token_price=2.0,
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.date().isoformat(),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        ]

    def collect_anthropic(
        self: object,
        source: ChannelSource,
        context: RunContext,
    ) -> list[PriceRecord]:
        raise RuntimeError("pricing page changed")

    monkeypatch.setattr(
        "llm_pricing.collectors.openai_openai.OpenAIOpenAICollector.collect",
        collect_openai,
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.anthropic_anthropic.AnthropicAnthropicCollector.collect",
        collect_anthropic,
    )

    result = CliRunner().invoke(
        app,
        [
            "collect",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
            "--allow-partial",
        ],
    )

    assert result.exit_code == 1
    assert output_path.exists()
    assert len(load_excel_records(output_path)) == 1
