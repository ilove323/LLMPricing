from __future__ import annotations

from datetime import datetime
from pathlib import Path

import typer

from llm_pricing.collectors.registry import default_registry
from llm_pricing.config import load_sources
from llm_pricing.export import export_excel
from llm_pricing.models import PriceRecord, RunContext
from llm_pricing.validate import validate_records

app = typer.Typer(help="Collect official LLM pricing and export Excel snapshots.")


@app.callback()
def main() -> None:
    """Collect official LLM pricing and export Excel snapshots."""


@app.command()
def collect(
    config: Path = typer.Option(Path("configs/pricing_sources.yaml"), help="Pricing source config path."),
    output: Path | None = typer.Option(None, help="Excel output path."),
    only_vendor: str | None = typer.Option(None, help="Only collect one vendor."),
    only_channel: str | None = typer.Option(None, help="Only collect one channel."),
    fail_fast: bool = typer.Option(False, help="Stop immediately when one channel fails."),
) -> None:
    """Collect pricing records and export an Excel file."""
    run_time = datetime.now()
    output_path = output or Path("output") / f"llm_pricing_{run_time:%Y-%m-%d_%H%M%S}.xlsx"
    context = RunContext(update_time=run_time)
    registry = default_registry()
    records: list[PriceRecord] = []
    failures: list[str] = []

    sources = load_sources(config)
    for source in sources:
        if only_vendor is not None and source.vendor_name != only_vendor:
            continue
        if only_channel is not None and source.channel_name != only_channel:
            continue
        try:
            collector = registry.get(source.collector)
            records.extend(collector.collect(source, context))
        except Exception as exc:
            message = f"{source.vendor_name}/{source.channel_name}: {exc}"
            if fail_fast:
                raise typer.BadParameter(message) from exc
            failures.append(message)

    validated = validate_records(records)
    export_excel(validated, output_path)
    typer.echo(f"exported {len(validated)} records to {output_path}")

    if failures:
        for failure in failures:
            typer.echo(f"failed: {failure}", err=True)
        raise typer.Exit(code=1)
