from __future__ import annotations

import re
from dataclasses import replace
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, parse_price, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class KimiKimiCollector:
    name = "kimi_kimi"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        records: list[PriceRecord] = []
        html_by_url = _pricing_pages(source, context)
        batch_pages: list[tuple[str, str]] = []
        for url, html in html_by_url.items():
            if url.rstrip("/").endswith("/pricing/batch"):
                batch_pages.append((url, html))
                continue
            page_source = replace(source, website_url=url)
            records.extend(_parse_html(html, page_source, context))
        standard_records = [record for record in records if _has_price(record)]
        for url, html in batch_pages:
            records.extend(_batch_records(html, url, standard_records))
        records = [record for record in records if _has_price(record)]
        return _dedupe(records)


def _pricing_pages(source: ChannelSource, context: RunContext) -> dict[str, str]:
    base_url = source.website_url
    pages: dict[str, str] = {}
    base_html = _fetch_required(base_url, context)
    if base_html:
        pages[base_url] = base_html

    index_url = _documentation_index_url(base_url)
    index_text = _fetch_required(index_url, context)
    urls = [*source.price_urls, *_discover_pricing_urls(base_url, base_html, index_text)]
    for url in urls:
        if url in pages:
            continue
        pages[url] = _fetch_required(url, context)
    return pages


def _fetch_required(url: str, context: RunContext) -> str:
    try:
        return fetch_text(url, context.timeout_seconds)
    except Exception as exc:
        raise RuntimeError(f"Kimi pricing page fetch failed: {url}") from exc


def _documentation_index_url(base_url: str) -> str:
    parts = urlparse(base_url)
    return f"{parts.scheme}://{parts.netloc}/docs/llms.txt"


def _discover_pricing_urls(base_url: str, *documents: str) -> list[str]:
    urls = [base_url]
    pattern = re.compile(r"https?://[^\s)\"']+/docs/pricing/[^\s)\"']+")
    for document in documents:
        for raw_url in pattern.findall(document):
            normalized = raw_url.rstrip(".,;")
            if normalized.endswith(".md"):
                normalized = normalized[:-3]
            if normalized not in urls:
                urls.append(normalized)
        soup = BeautifulSoup(document, "html.parser")
        for link in soup.find_all("a", href=True):
            resolved = urljoin(base_url, str(link.get("href"))).removesuffix(".md")
            if "/docs/pricing/" in resolved and resolved not in urls:
                urls.append(resolved)
    return urls


def _batch_records(
    html: str,
    website_url: str,
    standard_records: list[PriceRecord],
) -> list[PriceRecord]:
    text = clean_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    factor_match = re.search(r"标准模型价格的\s*(\d+(?:\.\d+)?)%", text)
    if factor_match is None:
        return []
    factor = float(factor_match.group(1)) / 100
    supported_models = {
        model.lower()
        for model in re.findall(r"\b(?:kimi|moonshot)-[a-z0-9.-]+\b", text, flags=re.I)
    }
    records: list[PriceRecord] = []
    for record in standard_records:
        if record.model_name.lower() not in supported_models:
            continue
        updates: dict[str, object] = {
            "traffic_type": "batch",
            "website_url": website_url,
        }
        for field_name in PRICE_VALUE_FIELDS:
            price = getattr(record, field_name)
            if price is not None:
                updates[field_name] = round(price * factor, 10)
        records.append(record.model_copy(update=updates))
    return records


def _parse_html(html: str, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[PriceRecord] = []
    for table in soup.find_all("table"):
        if isinstance(table, Tag):
            records.extend(_parse_table(table, source, context))
    records.extend(_parse_mdx_rows(html, source, context))
    return records


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = _rows(table)
    if len(rows) < 2:
        return []
    header = [_normalize_header(cell) for cell in rows[0]]
    if not {"model", "input_price_cache_miss", "output_price"}.issubset(header):
        return []

    records: list[PriceRecord] = []
    for row in rows[1:]:
        model_name = _cell(row, _index(header, "model"))
        if not model_name:
            continue
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type=_model_type(model_name),
                bill_condition=_bill_condition(_cell(row, _index(header, "context_window"))),
                input_token_price=parse_price(_cell(row, _index(header, "input_price_cache_miss"))),
                output_token_price=parse_price(_cell(row, _index(header, "output_price"))),
                cache_read_price=parse_price(_cell(row, _index(header, "input_price_cache_hit"))),
            )
        )
    return records


def _parse_mdx_rows(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    normalized = html.replace('\\"', '"')
    records: list[PriceRecord] = []
    six_column_pattern = re.compile(
        r'\["(?P<model>[^"]+)",\s*"1M tokens",\s*"(?P<cache>[^"]+)",\s*'
        r'"(?P<input>[^"]+)",\s*"(?P<output>[^"]+)",\s*"(?P<context>[\d,]+\s+tokens)"\]'
    )
    five_column_pattern = re.compile(
        r'\["(?P<model>[^"]+)",\s*"1M tokens",\s*"(?P<input>[^"]+)",\s*'
        r'"(?P<output>[^"]+)",\s*"(?P<context>[\d,]+\s+tokens)"\]'
    )
    for match in six_column_pattern.finditer(normalized):
        records.append(
            token_record(
                source,
                context,
                model_name=match.group("model"),
                model_type=_model_type(match.group("model")),
                bill_condition=_bill_condition(match.group("context")),
                input_token_price=parse_price(match.group("input")),
                output_token_price=parse_price(match.group("output")),
                cache_read_price=parse_price(match.group("cache")),
            )
        )
    for match in five_column_pattern.finditer(normalized):
        model_name = match.group("model")
        if any(record.model_name == model_name for record in records):
            continue
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type=_model_type(model_name),
                bill_condition=_bill_condition(match.group("context")),
                input_token_price=parse_price(match.group("input")),
                output_token_price=parse_price(match.group("output")),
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


def _normalize_header(value: str) -> str:
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "_", value).strip("_")
    aliases = {
        "input_price_cache_hit": "input_price_cache_hit",
        "input_price_cache_miss": "input_price_cache_miss",
        "output_price": "output_price",
        "context_window": "context_window",
    }
    return aliases.get(value, value)


def _index(header: list[str], name: str) -> int:
    return header.index(name) if name in header else -1


def _cell(cells: list[str], index: int) -> str:
    if index < 0:
        return ""
    return cells[index] if index < len(cells) else ""


def _bill_condition(context_window: str) -> str:
    tokens = re.search(r"\d[\d,]*", context_window)
    if tokens is None:
        return "default"
    return f"输入tokens<={tokens.group(0).replace(',', '')}"


def _model_type(model_name: str) -> str:
    if "code" in model_name:
        return "编码推理"
    if "vision" in model_name:
        return "多模态"
    if model_name.startswith("moonshot-v1"):
        return "生文"
    return "多模态"


def _dedupe(records: list[PriceRecord]) -> list[PriceRecord]:
    result: list[PriceRecord] = []
    seen: set[tuple[str, str, str]] = set()
    for record in records:
        key = (record.model_name, record.bill_condition, record.traffic_type)
        if key not in seen:
            result.append(record)
            seen.add(key)
    return result


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
