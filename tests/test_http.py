import httpx
import pytest

from llm_pricing.http import collect_paginated, fetch_text, post_json


def test_collect_paginated_reads_every_cursor_page() -> None:
    pages = {
        None: {"items": [{"id": 1}], "next": "cursor-2"},
        "cursor-2": {"items": [{"id": 2}], "next": None},
    }

    records = collect_paginated(
        fetch_page=lambda cursor, page_number: pages[cursor],
        extract_items=lambda page: page["items"],
        extract_next_cursor=lambda page: page["next"],
        max_pages=10,
    )

    assert records == [{"id": 1}, {"id": 2}]


def test_collect_paginated_stops_at_max_pages() -> None:
    with pytest.raises(RuntimeError, match="maximum page count"):
        collect_paginated(
            fetch_page=lambda cursor, page_number: {
                "items": [{"page": page_number}],
                "next": "again",
            },
            extract_items=lambda page: page["items"],
            extract_next_cursor=lambda page: page["next"],
            max_pages=2,
        )


def test_fetch_text_retries_retryable_status(monkeypatch) -> None:
    responses = [
        httpx.Response(502, text="bad gateway", request=httpx.Request("GET", "https://example.com/pricing")),
        httpx.Response(200, text="ok", request=httpx.Request("GET", "https://example.com/pricing")),
    ]
    calls: list[str] = []

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        calls.append(url)
        return responses.pop(0)

    monkeypatch.setattr("llm_pricing.http.httpx.get", fake_get)
    monkeypatch.setattr("llm_pricing.http.time.sleep", lambda seconds: None)

    assert fetch_text("https://example.com/pricing") == "ok"
    assert calls == ["https://example.com/pricing", "https://example.com/pricing"]


def test_post_json_retries_retryable_status(monkeypatch) -> None:
    responses = [
        httpx.Response(503, text="unavailable", request=httpx.Request("POST", "https://example.com/api")),
        httpx.Response(200, json={"ok": True}, request=httpx.Request("POST", "https://example.com/api")),
    ]
    calls: list[dict[str, object]] = []

    def fake_post(url: str, **kwargs: object) -> httpx.Response:
        calls.append(kwargs)
        return responses.pop(0)

    monkeypatch.setattr("llm_pricing.http.httpx.post", fake_post)
    monkeypatch.setattr("llm_pricing.http.time.sleep", lambda seconds: None)

    assert post_json("https://example.com/api", {"a": 1}) == {"ok": True}
    assert len(calls) == 2
    assert calls[0]["json"] == {"a": 1}
