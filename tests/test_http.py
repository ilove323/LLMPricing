import pytest

from llm_pricing.http import collect_paginated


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
