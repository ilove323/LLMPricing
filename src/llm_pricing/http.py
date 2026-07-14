from __future__ import annotations

import random
import time
from collections.abc import Callable
from threading import BoundedSemaphore
from typing import Any, TypeVar

import httpx

Page = TypeVar("Page")
Item = TypeVar("Item")

RETRY_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 5
MAX_CONCURRENT_REQUESTS = 6
_REQUEST_SEMAPHORE = BoundedSemaphore(MAX_CONCURRENT_REQUESTS)


def fetch_text(url: str, timeout_seconds: float = 30.0) -> str:
    response = _request_with_retries(
        httpx.get,
        url,
        timeout_seconds,
        headers=_headers(),
    )
    response.raise_for_status()
    return response.text


def post_json(
    url: str,
    payload: dict[str, object],
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    response = _request_with_retries(
        httpx.post,
        url,
        timeout_seconds,
        headers=_headers(),
        json=payload,
    )
    response.raise_for_status()
    data = response.json()
    return data if isinstance(data, dict) else {}


def _headers() -> dict[str, str]:
    return {"User-Agent": "LLMPricing/0.1"}


def _request_with_retries(
    request_func: Callable[..., httpx.Response],
    url: str,
    timeout_seconds: float,
    **kwargs: object,
) -> httpx.Response:
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            with _REQUEST_SEMAPHORE:
                response = request_func(
                    url,
                    timeout=timeout_seconds,
                    follow_redirects=True,
                    **kwargs,
                )
        except httpx.TimeoutException as exc:
            last_error = exc
            if attempt >= 1 or attempt == MAX_ATTEMPTS - 1:
                raise
            _sleep_before_retry(attempt)
            continue
        except httpx.NetworkError as exc:
            last_error = exc
            if attempt == MAX_ATTEMPTS - 1:
                raise
            _sleep_before_retry(attempt)
            continue
        if response.status_code not in RETRY_STATUS_CODES or attempt == MAX_ATTEMPTS - 1:
            return response
        _sleep_before_retry(attempt)
    if last_error is not None:
        raise last_error
    raise RuntimeError("request retry loop exited unexpectedly")


def _sleep_before_retry(attempt: int) -> None:
    base_delay = 0.5 * (2**attempt)
    time.sleep(base_delay + random.uniform(0, base_delay * 0.25))


def collect_paginated(
    fetch_page: Callable[[str | None, int], Page],
    extract_items: Callable[[Page], list[Item]],
    extract_next_cursor: Callable[[Page], str | None],
    max_pages: int,
) -> list[Item]:
    cursor: str | None = None
    page_number = 1
    items: list[Item] = []

    while True:
        if page_number > max_pages:
            raise RuntimeError(f"reached maximum page count: {max_pages}")
        page = fetch_page(cursor, page_number)
        items.extend(extract_items(page))
        next_cursor = extract_next_cursor(page)
        if next_cursor is None:
            break
        cursor = next_cursor
        page_number += 1

    return items
