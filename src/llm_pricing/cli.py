import typer

app = typer.Typer(help="Collect official LLM pricing and export Excel snapshots.")


@app.command()
def collect() -> None:
    """Collect pricing records and export an Excel file."""
    typer.echo("collector is not wired yet")
