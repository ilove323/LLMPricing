from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def render_html(url: str, timeout_seconds: float, virtual_time_budget_ms: int = 30000) -> str:
    chrome = _chrome_path()
    if chrome is None:
        return ""
    with tempfile.TemporaryDirectory(prefix="llmpricing-chrome-") as user_data_dir:
        command = [
            chrome,
            "--headless=new",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-extensions",
            "--disable-features=MediaRouter",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--disable-sync",
            "--no-first-run",
            f"--user-data-dir={user_data_dir}",
            f"--virtual-time-budget={virtual_time_budget_ms}",
            "--dump-dom",
            url,
        ]
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=min(max(timeout_seconds + 15, 30), 60),
            )
        except subprocess.TimeoutExpired as error:
            return _output_to_text(error.stdout or error.output)
    return completed.stdout


def _chrome_path() -> str | None:
    for command in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "chrome",
    ):
        path = shutil.which(command)
        if path:
            return path
    for path in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ):
        if Path(path).exists():
            return path
    return None


def _output_to_text(value: bytes | str | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="ignore")
    return value or ""
