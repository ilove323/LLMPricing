from __future__ import annotations

import html as html_lib
import json
import re
from collections.abc import Callable

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, parse_price, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext

PRICE_TOKEN_RE = re.compile(r"\{priceOf!([^!]+)!([^!}]+)(?:!opt)?\}")


def collect_provider(
    source: ChannelSource,
    context: RunContext,
    provider: str,
) -> list[PriceRecord]:
    html = fetch_text(source.website_url, context.timeout_seconds)
    soup = BeautifulSoup(html, "html.parser")
    records: list[PriceRecord] = []
    for table in soup.find_all("table"):
        if isinstance(table, Tag):
            records.extend(_parse_table(table, source, context, provider))
    for endpoint, markup in _pricing_components(soup):
        lookup = _pricing_lookup(endpoint, source, context)
        component_soup = BeautifulSoup(markup, "html.parser")
        for table in component_soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(
                    _parse_table(
                        table,
                        source,
                        context,
                        provider,
                        pricing_lookup=lookup,
                        bill_condition=_section_condition(table),
                    )
                )
    return [record for record in records if _has_price(record)]


def _parse_table(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
    provider: str,
    pricing_lookup: Callable[[str], float | None] | None = None,
    bill_condition: str | None = None,
) -> list[PriceRecord]:
    rows = _rows(table)
    if len(rows) < 2:
        return []
    header = [cell.lower() for cell in rows[0]]
    if provider == "Anthropic" and header[:2] == ["provider", "model name"]:
        return _anthropic_records(rows[1:], source, context, pricing_lookup)
    if provider == "Anthropic" and header[0] == "anthropic models":
        return _anthropic_model_records(
            rows[1:],
            header,
            source,
            context,
            pricing_lookup,
            bill_condition or "default",
        )
    if header[0] == f"{provider.lower()} models":
        return _model_table_records(
            rows[1:],
            header,
            source,
            context,
            pricing_lookup,
            bill_condition or "default",
        )
    return []


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _anthropic_records(
    rows: list[list[str]],
    source: ChannelSource,
    context: RunContext,
    pricing_lookup: Callable[[str], float | None] | None = None,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 5 or cells[0] != "Anthropic":
            continue
        model_name = cells[1]
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                bill_condition=_region_condition(cells[2]),
                input_token_price=_parse_price(cells[3], pricing_lookup),
                output_token_price=_parse_price(cells[4], pricing_lookup),
                cache_creation_price=_parse_price(cells[7], pricing_lookup)
                if len(cells) > 7
                else None,
                cache_read_price=_parse_price(cells[8], pricing_lookup) if len(cells) > 8 else None,
            )
        )
        if len(cells) > 6:
            records.append(
                token_record(
                    source,
                    context,
                    model_name=model_name,
                    bill_condition=_region_condition(cells[2]),
                    traffic_type="batch",
                    input_token_price=_parse_price(cells[5], pricing_lookup),
                    output_token_price=_parse_price(cells[6], pricing_lookup),
                )
            )
    return records


def _anthropic_model_records(
    rows: list[list[str]],
    header: list[str],
    source: ChannelSource,
    context: RunContext,
    pricing_lookup: Callable[[str], float | None] | None,
    bill_condition: str,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 3:
            continue
        records.append(
            token_record(
                source,
                context,
                model_name=cells[0],
                bill_condition=bill_condition,
                input_token_price=_value(
                    cells, header, pricing_lookup, "price per 1m input tokens"
                ),
                output_token_price=_value(
                    cells, header, pricing_lookup, "price per 1m output tokens"
                ),
                cache_creation_5m_price=_value(
                    cells,
                    header,
                    pricing_lookup,
                    "price per 1m input tokens (5m cache write)",
                ),
                cache_creation_1h_price=_value(
                    cells,
                    header,
                    pricing_lookup,
                    "price per 1m input tokens (1h cache write)",
                ),
                cache_read_price=_value(
                    cells,
                    header,
                    pricing_lookup,
                    "price per 1m input tokens (cache read)",
                ),
            )
        )
        records.append(
            token_record(
                source,
                context,
                model_name=cells[0],
                bill_condition=bill_condition,
                traffic_type="batch",
                input_token_price=_value(
                    cells,
                    header,
                    pricing_lookup,
                    "price per 1m input tokens (batch)",
                ),
                output_token_price=_value(
                    cells,
                    header,
                    pricing_lookup,
                    "price per 1m output tokens (batch)",
                ),
            )
        )
    return records


def _model_table_records(
    rows: list[list[str]],
    header: list[str],
    source: ChannelSource,
    context: RunContext,
    pricing_lookup: Callable[[str], float | None] | None = None,
    bill_condition: str = "default",
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 3:
            continue
        records.append(
            token_record(
                source,
                context,
                model_name=cells[0],
                bill_condition=bill_condition,
                input_token_price=_value(
                    cells,
                    header,
                    pricing_lookup,
                    "price per 1m input tokens",
                    "prce per 1m input tokens",
                ),
                cache_read_price=_value(
                    cells, header, pricing_lookup, "price per 1m cached input tokens"
                ),
                output_token_price=_value(
                    cells, header, pricing_lookup, "price per 1m output tokens"
                ),
            )
        )
    return records


def _value(
    cells: list[str],
    header: list[str],
    pricing_lookup: Callable[[str], float | None] | None,
    *names: str,
) -> float | None:
    for name in names:
        if name in header:
            index = header.index(name)
            return _parse_price(cells[index], pricing_lookup) if index < len(cells) else None
    return None


def _parse_price(value: str, pricing_lookup: Callable[[str], float | None] | None) -> float | None:
    match = PRICE_TOKEN_RE.fullmatch(value.strip())
    if match is not None and pricing_lookup is not None:
        return pricing_lookup(match.group(0))
    return parse_price(value)


def _pricing_components(soup: BeautifulSoup) -> list[tuple[str, str]]:
    components: list[tuple[str, str]] = []
    for element in soup.find_all(attrs={"data-pricing-markup": True}):
        if not isinstance(element, Tag):
            continue
        endpoint = element.get("data-pricing-endpoint")
        markup = element.get("data-pricing-markup")
        if not isinstance(endpoint, str) or not isinstance(markup, str):
            continue
        components.append((endpoint, html_lib.unescape(markup)))
    return components


def _pricing_lookup(
    endpoint: str,
    source: ChannelSource,
    context: RunContext,
) -> Callable[[str], float | None]:
    cache: dict[str, dict] = {}

    def lookup(placeholder: str) -> float | None:
        match = PRICE_TOKEN_RE.fullmatch(placeholder.strip())
        if match is None:
            return None
        path, token = match.groups()
        product, resource = path.split("/", maxsplit=1)
        url = f"{endpoint.rstrip('/')}/{product}/{source.default_currency}/current/{resource}.json"
        if url not in cache:
            cache[url] = json.loads(fetch_text(url, context.timeout_seconds))
        return _price_from_map(cache[url], token)

    return lookup


def _price_from_map(data: dict, token: str) -> float | None:
    regions = data.get("regions")
    if not isinstance(regions, dict):
        return None
    for region_values in regions.values():
        if not isinstance(region_values, dict):
            continue
        price_data = region_values.get(token)
        if isinstance(price_data, dict):
            return parse_price(str(price_data.get("price", "")))
    return None


def _section_condition(table: Tag) -> str:
    heading = table.find_previous(["h2", "h3", "h4"])
    if heading is None:
        return "default"
    return _normalize_condition(heading.get_text(" ", strip=True))


def _region_condition(value: str) -> str:
    if not value:
        return "default"
    normalized = _normalize_condition(value)
    return f"regions_{normalized[:80]}" if normalized else "default"


def _normalize_condition(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
