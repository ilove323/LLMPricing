from typer.testing import CliRunner

from llm_pricing.cli import app


def test_cli_help_displays_collect_command() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "collect" in result.stdout
