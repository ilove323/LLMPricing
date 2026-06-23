from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class MiniMaxTokenplanCollector:
    name = "minimax_tokenplan"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        records: list[PriceRecord] = []
        for table in soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(_parse_table(table, source, context))
        return [record for record in records if _has_price(record)]


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = _rows(table)
    if len(rows) < 2:
        return []
    header = [_clean_text(cell).lower() for cell in rows[0]]
    if header[:2] != ["price", "credits received"]:
        return []
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        if len(cells) < 2:
            continue
        package_price = _money(_cell(cells, 0))
        credits = _credits(_cell(cells, 1))
        if package_price is None or credits is None or credits == 0:
            continue
        records.append(
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name="Credits Package",
                model_type="积分",
                bill_type="按生成消耗积分(个)",
                bill_condition=f"{int(credits)}_credits",
                traffic_type="standard",
                credits_unit_price=package_price / credits,
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.strftime("%Y-%m-%d"),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        )
    return records


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _cell(cells: list[str], index: int) -> str:
    return cells[index] if index < len(cells) else ""


def _money(value: str) -> float | None:
    match = re.search(r"\$\s*([-+]?\d+(?:\.\d+)?)", value.replace(",", ""))
    return float(match.group(1)) if match else None


def _credits(value: str) -> float | None:
    match = re.search(r"([-+]?\d+(?:\.\d+)?)\s*credits?", value.replace(",", ""), flags=re.I)
    return float(match.group(1)) if match else None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
