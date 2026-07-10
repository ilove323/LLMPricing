from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext

REGION_CONDITIONS = {
    "全球": "全球",
    "美国多区域 (us)": "美国多区域(us)",
    "欧盟多区域 (eu)": "欧盟多区域(eu)",
    "所有区域的价格都相同的模型": "所有区域",
}


class AnthropicVertexAICollector:
    name = "anthropic_vertexai"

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
    header = rows[0]
    if header[0] != "模型" or not any("价格" in cell and "token" in cell for cell in header[1:]):
        return []
    if not any(row and row[0].startswith("Claude") for row in rows[1:]):
        return []

    region = _region_condition(table)
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        if len(cells) < 2 or not cells[0].startswith("Claude"):
            continue
        model_name, lifecycle_condition = _model_name_and_lifecycle(cells[0])
        for index, price_cell in enumerate(cells[1:], start=1):
            if index >= len(header):
                continue
            context_suffix = _context_suffix(header[index])
            if context_suffix is None:
                continue
            bill_condition = _bill_condition(
                region,
                context_suffix,
                lifecycle_condition,
            )
            standard = _prices(price_cell, batch=False)
            records.append(
                token_record(
                    source,
                    context,
                    model_name=model_name,
                    bill_condition=bill_condition,
                    input_token_price=standard.get("input"),
                    output_token_price=standard.get("output"),
                    cache_creation_price=standard.get("cache_creation"),
                    cache_creation_5m_price=standard.get("cache_creation_5m"),
                    cache_creation_1h_price=standard.get("cache_creation_1h"),
                    cache_read_price=standard.get("cache_read"),
                )
            )
            batch = _prices(price_cell, batch=True)
            records.append(
                token_record(
                    source,
                    context,
                    model_name=model_name,
                    bill_condition=bill_condition,
                    traffic_type="batch",
                    input_token_price=batch.get("input"),
                    output_token_price=batch.get("output"),
                    cache_creation_price=batch.get("cache_creation"),
                    cache_creation_5m_price=batch.get("cache_creation_5m"),
                    cache_creation_1h_price=batch.get("cache_creation_1h"),
                    cache_read_price=batch.get("cache_read"),
                )
            )
    return records


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _prices(value: str, batch: bool) -> dict[str, float | None]:
    prefix = "批量" if batch else ""
    generic_cache_label = f"{prefix}缓存写入"
    cache_creation_5m = _label_price(value, f"5 分钟{prefix}缓存写入")
    cache_creation_1h = _label_price(value, f"1 小时{prefix}缓存写入")
    return {
        "input": _label_price(value, f"{prefix}输入"),
        "output": _label_price(value, f"{prefix}输出"),
        "cache_creation": None
        if cache_creation_5m is not None or cache_creation_1h is not None
        else _label_price(value, generic_cache_label),
        "cache_creation_5m": cache_creation_5m,
        "cache_creation_1h": cache_creation_1h,
        "cache_read": _label_price(value, f"{prefix}缓存命中"),
    }


def _label_price(value: str, label: str) -> float | None:
    match = re.search(rf"{re.escape(label)}\s*[：:]\s*\$?\s*([-+]?\d+(?:\.\d+)?)", value)
    return float(match.group(1)) if match else None


def _region_condition(table: Tag) -> str:
    heading = table.find_previous(["h3", "h4"])
    if heading is None:
        return "default"
    value = clean_text(heading.get_text(" ", strip=True))
    if value in REGION_CONDITIONS:
        return REGION_CONDITIONS[value]
    normalized = re.sub(r"\s+", "-", value.strip())
    return f"区域: {normalized}" if normalized else "default"


def _context_suffix(header: str) -> str | None:
    if ">" in header:
        return "输入tokens>200k"
    if "<" in header or "=<" in header or "<=" in header:
        return "输入tokens<=200k"
    return None


def _bill_condition(*conditions: str) -> str:
    parts = [part for part in conditions if part and part != "default"]
    return "; ".join(parts) or "default"


def _model_name_and_lifecycle(value: str) -> tuple[str, str]:
    match = re.search(r"\s*[（(](?P<status>已弃用|已下线|deprecated)[）)]$", value, flags=re.I)
    if match is None:
        return value, ""
    return value[: match.start()].strip(), match.group("status")


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
