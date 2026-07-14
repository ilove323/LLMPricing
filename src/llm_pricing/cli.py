from __future__ import annotations

import time
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from llm_pricing.collectors.registry import CollectorRegistry, default_registry
from llm_pricing.config import load_sources
from llm_pricing.export import export_excel, load_excel_records, merge_history_records
from llm_pricing.models import ChannelSource, PriceRecord, RunContext
from llm_pricing.validate import validate_records

app = typer.Typer(help="Collect official LLM pricing and export Excel snapshots.")
EMPTY_RESULT_MAX_ATTEMPTS = 2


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
    workers: Annotated[
        int,
        typer.Option(help="Concurrent channel collectors."),
    ] = 10,
    allow_partial: Annotated[
        bool,
        typer.Option(help="Export partial results even when some channels fail."),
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
    if workers < 1:
        raise typer.BadParameter("workers must be >= 1")

    sources = load_sources(config)
    selected_sources = []
    for source in sources:
        if only_vendor is not None and source.vendor_name != only_vendor:
            continue
        if only_channel is not None and source.channel_name != only_channel:
            continue
        selected_sources.append(source)

    records, failures = _collect_sources(
        selected_sources,
        registry,
        context,
        workers=workers,
        fail_fast=fail_fast,
    )

    if failures and not allow_partial:
        for failure in failures:
            typer.echo(f"failed: {failure}", err=True)
        raise typer.Exit(code=1)

    previous_records = load_excel_records(previous_excel) if previous_excel is not None else []
    records_with_history = merge_history_records(records, previous_records)
    validated = validate_records(records_with_history)
    export_excel(validated, output_path)
    typer.echo(f"exported {len(validated)} records to {output_path}")

    if failures:
        for failure in failures:
            typer.echo(f"failed: {failure}", err=True)
        raise typer.Exit(code=1)


def _collect_sources(
    sources: list[ChannelSource],
    registry: CollectorRegistry,
    context: RunContext,
    workers: int,
    fail_fast: bool,
) -> tuple[list[PriceRecord], list[str]]:
    if workers == 1 or len(sources) <= 1:
        return _collect_sources_serially(sources, registry, context, fail_fast)

    records: list[PriceRecord] = []
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for source in sources:
            typer.echo(f"collecting: {_source_label(source)}")
        future_by_source: dict[Future[list[PriceRecord]], ChannelSource] = {
            executor.submit(_collect_one_source, source, registry, context): source
            for source in sources
        }
        for future in as_completed(future_by_source):
            source = future_by_source[future]
            try:
                source_records = future.result()
                records.extend(source_records)
                typer.echo(f"collected: {_source_label(source)} {len(source_records)} records")
            except Exception as exc:
                message = _failure_message(source, exc)
                typer.echo(f"failed: {message}", err=True)
                if fail_fast:
                    for pending in future_by_source:
                        pending.cancel()
                    raise typer.BadParameter(message) from exc
                failures.append(message)
    return records, failures


def _collect_sources_serially(
    sources: list[ChannelSource],
    registry: CollectorRegistry,
    context: RunContext,
    fail_fast: bool,
) -> tuple[list[PriceRecord], list[str]]:
    records: list[PriceRecord] = []
    failures: list[str] = []
    for source in sources:
        try:
            typer.echo(f"collecting: {_source_label(source)}")
            source_records = _collect_one_source(source, registry, context)
            records.extend(source_records)
            typer.echo(f"collected: {_source_label(source)} {len(source_records)} records")
        except Exception as exc:
            message = _failure_message(source, exc)
            typer.echo(f"failed: {message}", err=True)
            if fail_fast:
                raise typer.BadParameter(message) from exc
            failures.append(message)
    return records, failures


def _collect_one_source(
    source: ChannelSource,
    registry: CollectorRegistry,
    context: RunContext,
) -> list[PriceRecord]:
    collector = registry.get(source.collector)
    for attempt in range(EMPTY_RESULT_MAX_ATTEMPTS):
        records = collector.collect(source, context)
        if records:
            return records
        if attempt < EMPTY_RESULT_MAX_ATTEMPTS - 1:
            time.sleep(0.5)
    raise RuntimeError("collector returned no pricing records")


def _failure_message(source: ChannelSource, exc: Exception) -> str:
    return f"{source.vendor_name}/{source.channel_name}: {exc}"


def _source_label(source: ChannelSource) -> str:
    return f"{source.vendor_name}/{source.channel_name}"
