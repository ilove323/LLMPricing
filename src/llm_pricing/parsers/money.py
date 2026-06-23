from __future__ import annotations

import re


def parse_price_per_million(value: str) -> float:
    match = re.search(r"[-+]?\d+(?:\.\d+)?", value.replace(",", ""))
    if match is None:
        raise ValueError(f"cannot parse price from value: {value}")
    return float(match.group(0))
