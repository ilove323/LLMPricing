from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from llm_pricing.collectors.registry import default_registry
from llm_pricing.config import load_sources
from llm_pricing.export import export_excel, load_excel_records, merge_history_records
from llm_pricing.models import PriceRecord, RunContext
from llm_pricing.validate import validate_records

app = typer.Typer(help="Collect official LLM pricing and export Excel snapshots.")


@app.callback()
def main() -> None:
    """Collect official LLM pricing and export Excel snapshots."""


@app.command()
def collect(
    config: Annotated[
        Path,
        typer.Option(help="Pricing source config path."),
    ] = Path("configs/pricing_sources.yaml"),
    output: Annotated[
        Path | None,
        typer.Option(help="Excel output path."),
    ] = None,
    only_vendor: Annotated[
        str | None,
        typer.Option(help="Only collect one vendor."),
    ] = None,
    only_channel: Annotated[
        str | None,
        typer.Option(help="Only collect one channel."),
    ] = None,
    fail_fast: Annotated[
        bool,
        typer.Option(help="Stop immediately when one channel fails."),
    ] = False,
    previous_excel: Annotated[
        Path | None,
        typer.Option(help="Previous Excel snapshot for history comparison."),
    ] = None,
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

    previous_records = load_excel_records(previous_excel) if previous_excel is not None else []
    records_with_history = merge_history_records(records, previous_records)
    validated = validate_records(records_with_history)
    export_excel(validated, output_path)
    typer.echo(f"exported {len(validated)} records to {output_path}")

    if failures:
        for failure in failures:
            typer.echo(f"failed: {failure}", err=True)
        raise typer.Exit(code=1)
