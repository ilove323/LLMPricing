import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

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


def test_fetch_text_limits_concurrent_network_requests(monkeypatch) -> None:
    lock = Lock()
    active_requests = 0
    maximum_active_requests = 0

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        nonlocal active_requests, maximum_active_requests
        with lock:
            active_requests += 1
            maximum_active_requests = max(maximum_active_requests, active_requests)
        time.sleep(0.05)
        with lock:
            active_requests -= 1
        return httpx.Response(200, text="ok", request=httpx.Request("GET", url))

    monkeypatch.setattr("llm_pricing.http.httpx.get", fake_get)

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(
            executor.map(
                fetch_text,
                [f"https://example.com/pricing/{index}" for index in range(10)],
            )
        )

    assert results == ["ok"] * 10
    assert maximum_active_requests <= 6


def test_fetch_text_retries_four_transient_network_failures(monkeypatch) -> None:
    attempts = 0

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        request = httpx.Request("GET", url)
        if attempts < 5:
            raise httpx.ConnectError("temporary TLS failure", request=request)
        return httpx.Response(200, text="ok", request=request)

    monkeypatch.setattr("llm_pricing.http.httpx.get", fake_get)
    monkeypatch.setattr("llm_pricing.http.time.sleep", lambda seconds: None)

    assert fetch_text("https://example.com/pricing") == "ok"
    assert attempts == 5


def test_fetch_text_stops_after_two_timeout_attempts(monkeypatch) -> None:
    attempts = 0

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout(
            "pricing page timed out",
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("llm_pricing.http.httpx.get", fake_get)
    monkeypatch.setattr("llm_pricing.http.time.sleep", lambda seconds: None)

    with pytest.raises(httpx.ReadTimeout, match="timed out"):
        fetch_text("https://example.com/pricing")

    assert attempts == 2
