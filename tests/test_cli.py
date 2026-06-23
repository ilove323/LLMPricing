from pathlib import Path

from openpyxl import load_workbook
from typer.testing import CliRunner

from llm_pricing.cli import app
from llm_pricing.export import export_excel
from llm_pricing.models import PriceRecord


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
    sheet = load_workbook(output_path)["按输入输出tokens(百万)"]
    headers = [cell.value for cell in sheet[1]]
    history_column = headers.index("is_history") + 1
    input_price_column = headers.index("input_token_price") + 1
    history_values = [
        sheet.cell(row=row, column=history_column).value for row in range(2, sheet.max_row + 1)
    ]
    input_prices = [
        sheet.cell(row=row, column=input_price_column).value for row in range(2, sheet.max_row + 1)
    ]
    assert history_values == [1, 0]
    assert input_prices == [1, 2]
