from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

import httpx

Page = TypeVar("Page")
Item = TypeVar("Item")


def fetch_text(url: str, timeout_seconds: float = 30.0) -> str:
    response = httpx.get(
        url,
        timeout=timeout_seconds,
        headers={"User-Agent": "LLMPricing/0.1"},
        follow_redirects=True,
    )
    response.raise_for_status()
    return response.text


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
