from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from llm_pricing.collectors.common import clean_text, image_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class BlackForestLabsBFLCollector:
    name = "black_forest_labs_bfl"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        structured_records = _structured_data_records(html, source, context)
        if structured_records:
            return [
                record
                for record in _dedupe(structured_records)
                if _has_price(record)
            ]
        text = clean_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
        records: list[PriceRecord] = []
        records.extend(_visible_text_records(text, source, context))
        records.extend(_embedded_json_records(html, source, context))
        return [record for record in _dedupe(records) if _has_price(record)]


def _visible_text_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    pattern = re.compile(
        r"(?P<model>FLUX(?:\.\d+)?\s+\[[^\]]+\])\s+\$(?P<price>\d+(?:\.\d+)?)"
    )
    records: list[PriceRecord] = []
    for match in pattern.finditer(text):
        records.append(
            image_record(
                source,
                context,
                model_name=match.group("model"),
                price=float(match.group("price")),
            )
        )
    return records


def _structured_data_records(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[PriceRecord] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            payload = json.loads(script.string or "")
        except json.JSONDecodeError:
            continue
        graph = payload.get("@graph", []) if isinstance(payload, dict) else []
        if not isinstance(graph, list):
            continue
        for product in graph:
            if not isinstance(product, dict) or product.get("@type") != "Product":
                continue
            records.extend(_structured_product_records(product, source, context))
    records.extend(_reference_megapixel_records(html, source, context))
    return records


def _structured_product_records(
    product: dict[str, object],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    model_name = str(product.get("name") or "").strip()
    offers = product.get("offers")
    if not model_name or not isinstance(offers, dict):
        return []
    currency = str(offers.get("priceCurrency") or source.default_currency)
    if currency != source.default_currency:
        raise ValueError(
            f"BFL price currency mismatch for {model_name}: {currency}"
        )
    raw_specs = offers.get("priceSpecification")
    specs = raw_specs if isinstance(raw_specs, list) else [raw_specs]
    records: list[PriceRecord] = []
    for spec in specs:
        if not isinstance(spec, dict):
            continue
        price = _numeric_price(spec.get("price"))
        unit = str(spec.get("unitText") or "").lower()
        if price is None:
            continue
        if unit == "image":
            records.append(image_record(source, context, model_name, price))
        elif unit == "megapixel":
            records.append(
                _megapixel_record(
                    source,
                    context,
                    model_name,
                    price,
                    _megapixel_condition(str(spec.get("name") or "")),
                )
            )
    return records


def _reference_megapixel_records(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    decoded = html.replace('\\"', '"')
    card_pattern = re.compile(
        r'"apiEndpoint"\s*:\s*"[^"]+"(?P<body>.*?)(?="apiEndpoint"\s*:|$)',
        flags=re.S,
    )
    records: list[PriceRecord] = []
    for card in card_pattern.finditer(decoded):
        body = card.group("body")
        input_price = re.search(
            r'"inputMpPrice"\s*:\s*(?P<price>\d+(?:\.\d+)?)',
            body,
        )
        title = re.search(
            r'"title"\s*:\s*\[.*?"text"\s*:\s*"(?P<title>[^"]+)"',
            body,
            flags=re.S,
        )
        if input_price is None or title is None:
            continue
        price = float(input_price.group("price")) / 100
        if price <= 0:
            continue
        records.append(
            _megapixel_record(
                source,
                context,
                title.group("title"),
                price,
                "参考图片每个megapixel",
            )
        )
    return records


def _megapixel_condition(name: str) -> str:
    conditions = {
        "first megapixel": "生成图片的第1个megapixel",
        "additional megapixels": "生成图片第2个及以后每个megapixel",
        "per megapixel": "每个生成图片megapixel",
    }
    return conditions.get(name.lower(), name or "default")


def _megapixel_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    price: float,
    condition: str,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type="生图",
        bill_type="按图片像素数量(百万像素)",
        bill_condition=condition,
        traffic_type="standard",
        image_megapixel_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _numeric_price(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _embedded_json_records(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    pattern = re.compile(
        r'apiEndpoint\\?":\\?"/v1/(?P<slug>flux-2-[a-z0-9-]+).*?'
        r'first generated megapixel is charged \$(?P<price>\d+(?:\.\d+)?)',
        flags=re.S,
    )
    records: list[PriceRecord] = []
    for match in pattern.finditer(html):
        records.append(
            image_record(
                source,
                context,
                model_name=_model_name(match.group("slug")),
                price=float(match.group("price")),
                bill_condition="首个生成 megapixel",
            )
        )
    return records


def _model_name(slug: str) -> str:
    suffix = slug.removeprefix("flux-2-")
    return f"FLUX.2 [{suffix}]"


def _dedupe(records: list[PriceRecord]) -> list[PriceRecord]:
    result: list[PriceRecord] = []
    seen: set[tuple[object, ...]] = set()
    for record in records:
        key = tuple(record.model_dump().items())
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
