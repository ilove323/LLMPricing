from __future__ import annotations

import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_linux_collection_script_is_atomic_and_history_aware() -> None:
    script = PROJECT_ROOT / "scripts" / "collect_prices.sh"

    subprocess.run(["bash", "-n", str(script)], check=True)
    content = script.read_text(encoding="utf-8")

    assert "set -Eeuo pipefail" in content
    assert "flock -n" in content
    assert "--previous-excel" in content
    assert "--workers" in content
    assert "mv -f" in content


def test_systemd_timer_runs_four_times_daily_and_catches_up() -> None:
    service = (PROJECT_ROOT / "deploy" / "systemd" / "llm-pricing.service").read_text(
        encoding="utf-8"
    )
    timer = (PROJECT_ROOT / "deploy" / "systemd" / "llm-pricing.timer").read_text(
        encoding="utf-8"
    )

    assert "ExecStart=/opt/llm-pricing/scripts/collect_prices.sh" in service
    assert "OnCalendar=*-*-* 00,06,12,18:15:00" in timer
    assert "Persistent=true" in timer
