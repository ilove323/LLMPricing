from pathlib import Path

from typer.testing import CliRunner

from llm_pricing.cli import app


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
