from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, infer_model_type, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class OpenAIAzureFoundryCollector:
    name = "openai_azurefoundry"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        records: list[PriceRecord] = []
        for table in soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(_parse_table(table, source, context))
        return _dedupe_exact([record for record in records if _has_price(record)])


def _parse_table(table: Tag, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
    rows = table.find_all("tr")
    if len(rows) < 2:
        return []
    header = [
        clean_text(cell.get_text(" ", strip=True)).lower()
        for cell in rows[0].find_all(["th", "td"])
    ]
    if not header or header[0] != "model":
        return []

    records: list[PriceRecord] = []
    current_raw_model = ""
    for row in rows[1:]:
        cells = row.find_all(["td", "th"])
        if len(cells) < 2:
            continue
        has_deployment_column = len(header) > 1 and header[1] == ""
        if len(cells) >= len(header) or not has_deployment_column:
            current_raw_model = clean_text(cells[0].get_text(" ", strip=True))
            indexed_cells = {
                index: cell for index, cell in enumerate(cells[: len(header)])
            }
        elif current_raw_model and len(cells) == len(header) - 1:
            indexed_cells = {index + 1: cell for index, cell in enumerate(cells)}
        else:
            continue
        if not current_raw_model:
            continue
        raw_model_name = current_raw_model
        model_name, base_condition = _model_name_and_condition(raw_model_name)
        if has_deployment_column and 1 in indexed_cells:
            deployment = clean_text(indexed_cells[1].get_text(" ", strip=True))
            if deployment and deployment.upper() != "N/A":
                base_condition = _join_conditions(
                    base_condition,
                    f"部署类型: {deployment}",
                )
        for index, cell in indexed_cells.items():
            if index == 0 or index >= len(header):
                continue
            traffic_type = _traffic_type(header[index])
            if traffic_type is None:
                continue
            for region_condition, prices in _regional_prices_from_cell(cell):
                records.append(
                    token_record(
                        source,
                        context,
                        model_name=model_name,
                        model_type=_azure_model_type(model_name),
                        bill_condition=_join_conditions(
                            base_condition,
                            region_condition,
                        ),
                        traffic_type=traffic_type,
                        input_token_price=prices.get("input"),
                        cache_read_price=prices.get("cached input"),
                        output_token_price=prices.get("output"),
                    )
                )
    return records


def _traffic_type(header: str) -> str | None:
    if "batch" in header:
        return "batch"
    if "priority" in header:
        return "priority"
    if "pricing" in header:
        return "standard"
    return None


def _regional_prices_from_cell(cell: Tag) -> list[tuple[str, dict[str, float]]]:
    spans = cell.find_all(attrs={"data-amount": True})
    amounts_by_label: dict[str, dict[str, float]] = {}
    for span in spans:
        if not isinstance(span, Tag):
            continue
        label = _span_price_label(span)
        if label not in {"input", "cached input", "output"}:
            continue
        amounts_by_label.setdefault(label, _regional_amounts(span.get("data-amount")))
    labels = [
        label for label in ("input", "cached input", "output") if label in amounts_by_label
    ]
    regions = sorted(
        {
            region
            for amount_map in amounts_by_label.values()
            for region in amount_map
        }
    )
    grouped: dict[tuple[float | None, ...], list[str]] = {}
    for region in regions:
        signature = tuple(amounts_by_label[label].get(region) for label in labels)
        if not any(value is not None for value in signature):
            continue
        grouped.setdefault(signature, []).append(region)

    results: list[tuple[str, dict[str, float]]] = []
    include_regions = len(grouped) > 1
    for signature, matching_regions in grouped.items():
        prices = {
            label: value
            for label, value in zip(labels, signature, strict=True)
            if value is not None
        }
        condition = f"区域: {', '.join(matching_regions)}" if include_regions else ""
        results.append((condition, prices))
    return results


def _span_price_label(span: Tag) -> str:
    parts: list[str] = []
    sibling = span.previous_sibling
    while sibling is not None:
        if isinstance(sibling, Tag) and (
            sibling.name == "br" or sibling.has_attr("data-amount")
        ):
            break
        if isinstance(sibling, Tag):
            parts.append(sibling.get_text(" ", strip=True))
        else:
            parts.append(str(sibling))
        sibling = sibling.previous_sibling
    return clean_text(" ".join(reversed(parts))).lower().rstrip(":")


def _regional_amounts(raw: object) -> dict[str, float]:
    if not isinstance(raw, str):
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    regional = data.get("regional")
    if not isinstance(regional, dict):
        return {}
    return {
        str(region): float(value)
        for region, value in regional.items()
        if isinstance(value, int | float)
    }


def _model_name_and_condition(value: str) -> tuple[str, str]:
    conditions: list[str] = []
    deployment_match = re.search(
        r"(?:\s+|-)(?P<scope>US/EU\s*[–-]\s*Data Zones?|Data Zones?|Global|Regional)$",
        value,
        flags=re.I,
    )
    if deployment_match is not None:
        raw_scope = deployment_match.group("scope")
        scope = "Data Zone" if "data zone" in raw_scope.lower() else raw_scope.title()
        conditions.append(f"部署类型: {scope}")
        value = value[: deployment_match.start()].strip()

    context_match = re.search(
        r"\s*\((?P<operator>[<>])\s*(?P<limit>\d+)k context length\)",
        value,
        flags=re.I,
    )
    if context_match is not None:
        conditions.append(
            f"上下文tokens{context_match.group('operator')}{context_match.group('limit')}k"
        )
        value = (value[: context_match.start()] + value[context_match.end() :]).strip()
    return value, "; ".join(conditions) or "default"


def _join_conditions(*conditions: str) -> str:
    values = [value for value in conditions if value and value != "default"]
    return "; ".join(values) or "default"


def _azure_model_type(model_name: str) -> str:
    if "fine-tuning" in model_name.lower() or "fine tuning" in model_name.lower():
        return "微调"
    return infer_model_type(model_name)


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)


def _dedupe_exact(records: list[PriceRecord]) -> list[PriceRecord]:
    result: list[PriceRecord] = []
    seen: set[tuple[object, ...]] = set()
    for record in records:
        key = tuple(record.model_dump().items())
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result
