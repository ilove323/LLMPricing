from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src" / "llm_pricing"
COLLECTOR_ROOT = SRC_ROOT / "collectors"


def test_collectors_do_not_hardcode_pricing_urls() -> None:
    findings = []
    for path in COLLECTOR_ROOT.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "http://" in source or "https://" in source:
            findings.append(path.name)

    assert findings == []


def test_runtime_has_no_browser_dependency_or_process_call() -> None:
    forbidden = ("playwright", "selenium", "pyppeteer", "chromium", "google-chrome")
    findings = []
    for path in SRC_ROOT.rglob("*.py"):
        source = path.read_text(encoding="utf-8").lower()
        for marker in forbidden:
            if marker in source:
                findings.append((path.relative_to(PROJECT_ROOT), marker))

    assert findings == []
