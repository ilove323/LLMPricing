from __future__ import annotations

import html as html_lib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, parse_price, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext

PRICE_TOKEN_RE = re.compile(
    r"\{priceOf!(?P<path>[^!]+)!(?P<token>[^!}]+)(?P<suffix>(?:![^!}]+)*)\}"
)


@dataclass(frozen=True)
class _Promotion:
    current_input: float
    current_output: float
    current_until: str
    future_input: float
    future_output: float
    future_from: str


def collect_provider(
    source: ChannelSource,
    context: RunContext,
    provider: str,
) -> list[PriceRecord]:
    html = fetch_text(source.website_url, context.timeout_seconds)
    soup = BeautifulSoup(html, "html.parser")
    promotions = _anthropic_promotions(soup) if provider == "Anthropic" else {}
    records: list[PriceRecord] = []
    for table in soup.find_all("table"):
        if isinstance(table, Tag):
            records.extend(
                _parse_table(
                    table,
                    source,
                    context,
                    provider,
                    bill_condition=_section_condition(table),
                    promotions=promotions,
                )
            )
    for endpoint, markup in _pricing_components(soup):
        component_soup = BeautifulSoup(markup, "html.parser")
        bill_condition = _component_condition(component_soup)
        lookup = _pricing_lookup(endpoint, source, context, bill_condition)
        for table in component_soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(
                    _parse_table(
                        table,
                        source,
                        context,
                        provider,
                        pricing_lookup=lookup,
                        bill_condition=bill_condition,
                        promotions=promotions,
                    )
                )
    return _dedupe_exact_records([record for record in records if _has_price(record)])


def _parse_table(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
    provider: str,
    pricing_lookup: Callable[[str], float | None] | None = None,
    bill_condition: str | None = None,
    promotions: dict[str, _Promotion] | None = None,
) -> list[PriceRecord]:
    promotions = promotions or {}
    rows = _rows(table)
    if len(rows) < 2:
        return []
    header = [cell.lower() for cell in rows[0]]
    if provider == "Anthropic" and header[:2] == ["provider", "model name"]:
        return _anthropic_records(
            rows[1:], source, context, pricing_lookup, promotions
        )
    if provider == "Anthropic" and header[0] == "anthropic models":
        return _anthropic_model_records(
            rows[1:],
            header,
            source,
            context,
            pricing_lookup,
            bill_condition or "default",
            promotions,
        )
    if header[0] == f"{provider.lower()} models":
        return _model_table_records(
            rows[1:],
            header,
            source,
            context,
            provider,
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
    promotions: dict[str, _Promotion] | None = None,
) -> list[PriceRecord]:
    promotions = promotions or {}
    records: list[PriceRecord] = []
    for cells in rows:
        if len(cells) < 5 or cells[0] != "Anthropic":
            continue
        model_name, model_condition = _anthropic_model_name_and_condition(
            cells[1], promotions
        )
        bill_condition = _join_conditions(
            _region_condition(cells[2]),
            model_condition,
        )
        standard_record = token_record(
            source,
            context,
            model_name=model_name,
            model_type=_provider_model_type("Anthropic", model_name),
            bill_condition=bill_condition,
            input_token_price=_parse_price(cells[3], pricing_lookup),
            output_token_price=_parse_price(cells[4], pricing_lookup),
            cache_creation_price=_parse_price(cells[7], pricing_lookup)
            if len(cells) > 7
            else None,
            cache_read_price=_parse_price(cells[8], pricing_lookup) if len(cells) > 8 else None,
        )
        records.append(_with_explicit_effective_date(standard_record))
        if len(cells) > 6:
            batch_record = token_record(
                    source,
                    context,
                    model_name=model_name,
                    model_type=_provider_model_type("Anthropic", model_name),
                    bill_condition=bill_condition,
                    traffic_type="batch",
                    input_token_price=_parse_price(cells[5], pricing_lookup),
                    output_token_price=_parse_price(cells[6], pricing_lookup),
                )
            records.append(_with_explicit_effective_date(batch_record))
    return records


def _anthropic_model_records(
    rows: list[list[str]],
    header: list[str],
    source: ChannelSource,
    context: RunContext,
    pricing_lookup: Callable[[str], float | None] | None,
    bill_condition: str,
    promotions: dict[str, _Promotion],
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    standard_condition, standard_traffic_type = _condition_and_traffic_type(bill_condition)
    for cells in rows:
        if len(cells) < 3:
            continue
        model_name, model_condition = _anthropic_model_name_and_condition(
            cells[0], promotions
        )
        current_condition = _join_conditions(
            standard_condition,
            model_condition,
        )
        input_price = _value(
            cells, header, pricing_lookup, "price per 1m input tokens"
        )
        output_price = _value(
            cells, header, pricing_lookup, "price per 1m output tokens"
        )
        standard_record = token_record(
                source,
                context,
                model_name=model_name,
                model_type=_provider_model_type("Anthropic", model_name),
                bill_condition=current_condition,
                traffic_type=standard_traffic_type,
                input_token_price=input_price,
                output_token_price=output_price,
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
        records.append(_with_explicit_effective_date(standard_record))
        promotion = promotions.get(model_name)
        if (
            promotion is not None
            and input_price == promotion.current_input
            and output_price == promotion.current_output
        ):
            future_record = token_record(
                source,
                context,
                model_name=model_name,
                model_type=_provider_model_type("Anthropic", model_name),
                bill_condition=_join_conditions(
                    standard_condition,
                    f"自{promotion.future_from}起",
                ),
                traffic_type=standard_traffic_type,
                input_token_price=promotion.future_input,
                output_token_price=promotion.future_output,
            )
            records.append(_with_explicit_effective_date(future_record))
        batch_record = token_record(
                source,
                context,
                model_name=model_name,
                model_type=_provider_model_type("Anthropic", model_name),
                bill_condition=current_condition,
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
        records.append(_with_explicit_effective_date(batch_record))
    return records


def _anthropic_promotions(soup: BeautifulSoup) -> dict[str, _Promotion]:
    text = clean_text(soup.get_text(" ", strip=True))
    pattern = re.compile(
        r"\*IMPORTANT:\s*(?P<model>Claude\s+.+?)\s+promotional launch pricing of\s+"
        r"\$(?P<current_input>\d+(?:\.\d+)?)/\$(?P<current_output>\d+(?:\.\d+)?)\s+"
        r"per million input/output tokens is in effect through\s+"
        r"(?P<until>[A-Za-z]+\s+\d{1,2},\s+\d{4}),\s+after which the standard pricing of\s+"
        r"\$(?P<future_input>\d+(?:\.\d+)?)/\$(?P<future_output>\d+(?:\.\d+)?)",
        flags=re.I,
    )
    promotions: dict[str, _Promotion] = {}
    for match in pattern.finditer(text):
        until = datetime.strptime(match.group("until"), "%B %d, %Y").date()
        promotions[clean_text(match.group("model"))] = _Promotion(
            current_input=float(match.group("current_input")),
            current_output=float(match.group("current_output")),
            current_until=until.isoformat(),
            future_input=float(match.group("future_input")),
            future_output=float(match.group("future_output")),
            future_from=(until + timedelta(days=1)).isoformat(),
        )
    return promotions


def _anthropic_model_name_and_condition(
    value: str,
    promotions: dict[str, _Promotion],
) -> tuple[str, str]:
    conditions: list[str] = []
    extended = re.search(
        r"\s*\(Public Extended Access,\s*Effective\s+"
        r"(?P<date>\d{1,2}\s+[A-Za-z]{3}\s+\d{4})\)$",
        value,
        flags=re.I,
    )
    if extended is not None:
        effective_date = datetime.strptime(extended.group("date"), "%d %b %Y").date()
        conditions.extend(["公开扩展访问", f"自{effective_date.isoformat()}起"])
        value = value[: extended.start()].strip()
    if value.endswith("*"):
        value = value[:-1].strip()
        promotion = promotions.get(value)
        conditions.append(
            f"截至{promotion.current_until}" if promotion else "官网脚注标记"
        )
    return value, "; ".join(conditions)


def _join_conditions(*conditions: str) -> str:
    values = [condition for condition in conditions if condition and condition != "default"]
    return "; ".join(values) or "default"


def _with_explicit_effective_date(record: PriceRecord) -> PriceRecord:
    match = re.search(r"自(?P<date>\d{4}-\d{2}-\d{2})起", record.bill_condition)
    if match is None:
        return record
    return record.model_copy(update={"effective_date": match.group("date")})


def _model_table_records(
    rows: list[list[str]],
    header: list[str],
    source: ChannelSource,
    context: RunContext,
    provider: str,
    pricing_lookup: Callable[[str], float | None] | None = None,
    bill_condition: str = "default",
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    normalized_condition, traffic_type = _condition_and_traffic_type(bill_condition)
    for cells in rows:
        if len(cells) < 3:
            continue
        model_name = cells[0]
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type=_provider_model_type(provider, model_name),
                bill_condition=normalized_condition,
                traffic_type=traffic_type,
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
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type=_provider_model_type(provider, model_name),
                bill_condition=normalized_condition,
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


def _provider_model_type(provider: str, model_name: str) -> str:
    normalized = model_name.lower()
    if provider == "Anthropic":
        if "claude instant" in normalized or re.search(r"\bclaude 2(?:\.|\b)", normalized):
            return "生文"
        return "多模态"
    if provider == "DeepSeek":
        return "编码推理"
    if provider == "OpenAI":
        if "safeguard" in normalized:
            return "生文"
        if "gpt-oss" in normalized:
            return "编码推理"
    if provider == "Meta":
        if "llama 4" in normalized:
            return "多模态"
        if "llama 3.2" in normalized and re.search(r"\b(?:11|90)b\b", normalized):
            return "多模态"
        return "生文"
    return "多模态"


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
    stripped = value.strip()
    match = PRICE_TOKEN_RE.fullmatch(stripped)
    if match is not None and pricing_lookup is not None:
        return pricing_lookup(match.group(0))
    if "{priceOf!" in stripped:
        return None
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
    bill_condition: str = "default",
) -> Callable[[str], float | None]:
    cache: dict[str, dict] = {}

    def lookup(placeholder: str) -> float | None:
        match = PRICE_TOKEN_RE.fullmatch(placeholder.strip())
        if match is None:
            return None
        path = match.group("path")
        token = match.group("token")
        multiplier = _price_multiplier(match.group("suffix"))
        product, resource = path.split("/", maxsplit=1)
        url = f"{endpoint.rstrip('/')}/{product}/{source.default_currency}/current/{resource}.json"
        if url not in cache:
            cache[url] = json.loads(fetch_text(url, context.timeout_seconds))
        price = _price_from_map(cache[url], token, bill_condition)
        return round(price * multiplier, 10) if price is not None else None

    return lookup


def _price_multiplier(suffix: str) -> float:
    parts = [part for part in suffix.split("!") if part and part != "opt"]
    for index, part in enumerate(parts[:-1]):
        if part == "*":
            try:
                return float(parts[index + 1])
            except ValueError:
                return 1.0
    return 1.0


def _price_from_map(data: dict, token: str, bill_condition: str = "default") -> float | None:
    regions = data.get("regions")
    if not isinstance(regions, dict):
        return None
    preferred_region = _preferred_region(regions, bill_condition)
    if preferred_region is not None:
        price_data = preferred_region.get(token)
        if isinstance(price_data, dict):
            return parse_price(str(price_data.get("price", "")))
    for region_values in regions.values():
        if not isinstance(region_values, dict):
            continue
        price_data = region_values.get(token)
        if isinstance(price_data, dict):
            return parse_price(str(price_data.get("price", "")))
    return None


def _section_condition(table: Tag) -> str:
    parts: list[str] = []
    tab_label = _tabpanel_label(table)
    if tab_label:
        parts.append(tab_label)
    nearby_text = _nearby_condition_text(table)
    if nearby_text:
        parts.append(nearby_text)
    if parts:
        return "; ".join(parts)
    heading = table.find_previous(["h2", "h3", "h4"])
    if heading is None:
        return "default"
    return clean_text(heading.get_text(" ", strip=True)) or "default"


def _component_condition(soup: BeautifulSoup) -> str:
    heading = soup.find(["h2", "h3", "h4"])
    if heading is None:
        return "default"
    return clean_text(heading.get_text(" ", strip=True)) or "default"


def _nearby_condition_text(table: Tag) -> str:
    texts: list[str] = []
    current: Tag | None = table
    while current is not None and len(texts) < 3:
        previous = current.find_previous_sibling()
        while isinstance(previous, Tag) and len(texts) < 3:
            if previous.find("table") is not None:
                break
            text = _condition_text(previous)
            if text:
                texts.append(text)
            previous = previous.find_previous_sibling()
        parent = current.parent
        current = parent if isinstance(parent, Tag) and parent.name != "body" else None
    texts.reverse()
    return "; ".join(texts)


def _tabpanel_label(table: Tag) -> str:
    panel = table.find_parent(attrs={"role": "tabpanel"})
    if not isinstance(panel, Tag):
        return ""
    label_id = panel.get("aria-labelledby")
    if not isinstance(label_id, str):
        return ""
    root = table.find_parent()
    while isinstance(root, Tag) and root.parent is not None:
        root = root.parent
    label = root.find(id=label_id) if isinstance(root, Tag) else None
    if not isinstance(label, Tag):
        return ""
    text = clean_text(label.get_text(" ", strip=True))
    return text if text.lower() in {"standard", "priority", "flex", "batch"} else ""


def _condition_text(element: Tag) -> str:
    text = clean_text(element.get_text(" ", strip=True))
    if not text:
        return ""
    lower = text.lower()
    if "price per" in lower or "models" in lower:
        return ""
    if "pricing is dependent" in lower or "ai21 labs" in lower:
        return ""
    if "standard priority flex" in lower:
        return ""
    if "model customization" in lower and "region" not in lower:
        return ""
    if lower in {"openai", "deepseek", "anthropic"}:
        return ""
    if len(text) > 220:
        return ""
    if "region" not in lower and not any(
        marker in lower
        for marker in (
            "on-demand",
            "cross-region",
            "standard",
            "priority",
            "flex",
            "batch",
            "geo",
        )
    ):
        return ""
    return _human_condition(text)


def _condition_and_traffic_type(value: str) -> tuple[str, str]:
    normalized = clean_text(value) or "default"
    lower = normalized.lower()
    traffic_type = "standard"
    if "batch" in lower or "批量" in lower:
        traffic_type = "batch"
    elif "priority" in lower or "优先" in lower:
        traffic_type = "priority"
    elif "flex" in lower or "灵活" in lower:
        traffic_type = "flex"

    for prefix in ("standard; ", "priority; ", "flex; ", "batch; "):
        if lower.startswith(prefix):
            normalized = normalized.split("; ", maxsplit=1)[1]
            lower = normalized.lower()
            break

    tier_only_markers = (
        "standard",
        "priority",
        "flex",
        "batch",
        "batch pricing",
        "batch tier pricing",
        "priority pricing",
        "priority tier pricing",
        "flex pricing",
        "flex tier pricing",
        "standard pricing",
        "standard tier pricing",
        "on-demand pricing",
    )
    if lower in tier_only_markers or lower.endswith(" tier pricing"):
        return "default", traffic_type
    return _human_condition(normalized), traffic_type


def _human_condition(value: str) -> str:
    normalized = clean_text(value)
    if not normalized:
        return ""

    replacements = {
        "Geo and In-region Cross-region Inference": "Geo和区域内/跨区域推理",
        "Global Cross-region Inference": "全球跨区域推理",
        "Geo and In-region on-demand inference": "Geo和区域内按需推理",
        "On-Demand pricing": "按需计费",
        "Regions:": "区域:",
        "Region:": "区域:",
    }
    for raw, replacement in replacements.items():
        normalized = normalized.replace(raw, replacement)

    parts = [
        part.strip()
        for part in normalized.split(";")
        if part.strip()
        and part.strip().lower()
        not in {
            "default",
            "standard",
            "priority",
            "flex",
            "batch",
            "standard pricing",
            "priority pricing",
            "flex pricing",
            "batch pricing",
            "standard tier pricing",
            "priority tier pricing",
            "flex tier pricing",
            "batch tier pricing",
        }
    ]
    return "; ".join(dict.fromkeys(parts)) or "default"


def _region_condition(value: str) -> str:
    if not value:
        return "default"
    normalized = clean_text(value)
    return f"regions: {normalized}" if normalized else "default"


def _normalize_condition(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _preferred_region(
    regions: dict[object, object],
    bill_condition: str,
) -> dict | None:
    normalized_condition = _normalize_condition(bill_condition)
    for region_name, region_values in regions.items():
        if not isinstance(region_name, str) or not isinstance(region_values, dict):
            continue
        normalized_region = _normalize_condition(region_name)
        if normalized_region and normalized_region in normalized_condition:
            return region_values
    for default_region in ("US East (N. Virginia)", "US West (Oregon)"):
        region_values = regions.get(default_region)
        if isinstance(region_values, dict):
            return region_values
    return None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)


def _dedupe_exact_records(records: list[PriceRecord]) -> list[PriceRecord]:
    deduped: list[PriceRecord] = []
    seen: set[tuple[object, ...]] = set()
    for record in records:
        key = tuple(record.model_dump().get(field_name) for field_name in PriceRecord.model_fields)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped
