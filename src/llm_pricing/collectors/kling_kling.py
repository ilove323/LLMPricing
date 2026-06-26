from __future__ import annotations

import json
import re

from llm_pricing.collectors.common import image_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class KlingKlingCollector:
    name = "kling_kling"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        records = [
            *_image_records(html, source, context),
            *_video_records(html, source, context),
        ]
        return [record for record in records if _has_price(record)]


def _image_records(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    pattern = re.compile(
        r'"capabilities":(?P<capabilities>\[[^\]]+\]|"[^"]+")'
        r'.{0,300}?"model":"(?P<model>[^"]+)"'
        r'.{0,300}?"prices":(?P<prices>\[[^\]]+\]|"[^"]+")'
        r'.{0,300}?"specs":(?P<specs>\[[^\]]+\]|"[^"]+")',
        flags=re.S,
    )
    for match in pattern.finditer(html):
        model_name = match.group("model")
        if not model_name.lower().startswith("kling"):
            continue
        capabilities = _as_list(match.group("capabilities"))
        specs = _as_list(match.group("specs"))
        prices = _as_list(match.group("prices"))
        for index, price_text in enumerate(prices):
            price = _yuan_price(price_text)
            if price is None:
                continue
            capability = _at(capabilities, index) or _at(capabilities, 0)
            spec = _at(specs, index)
            display_name = " ".join(part for part in [model_name, spec, capability] if part)
            records.append(
                image_record(
                    source,
                    context,
                    model_name=display_name,
                    price=price,
                    bill_condition="; ".join(part for part in [spec, capability] if part)
                    or "default",
                )
            )
    return records


def _video_records(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    pattern = re.compile(
        r'"function":(?P<functions>\[[^\]]+\]|"[^"]+")'
        r'.{0,300}?"model":"(?P<model>[^"]+)"'
        r'.{0,500}?"p720":(?P<p720>\[[^\]]+\]|"[^"]+")'
        r'.{0,500}?"p1080":(?P<p1080>\[[^\]]+\]|"[^"]+")'
        r'.{0,500}?"p4k":(?P<p4k>\[[^\]]+\]|"[^"]+")',
        flags=re.S,
    )
    for match in pattern.finditer(html):
        model_name = match.group("model")
        if not model_name.lower().startswith("kling"):
            continue
        functions = _as_list(match.group("functions"))
        for resolution in ("p720", "p1080", "p4k"):
            for index, price_text in enumerate(_as_list(match.group(resolution))):
                price = _yuan_price(price_text)
                if price is None:
                    continue
                function = _at(functions, index) or _at(functions, 0)
                resolution_label = resolution.removeprefix("p") + "p"
                records.append(
                    PriceRecord(
                        vendor_name=source.vendor_name,
                        channel_name=source.channel_name,
                        model_name=f"{model_name} {resolution_label} {function}".strip(),
                        model_type="视频",
                        bill_type="按视频生成时长(秒)",
                        bill_condition="; ".join(
                            part for part in [resolution_label, function] if part
                        )
                        or "default",
                        traffic_type="standard",
                        video_duration_price=price,
                        currency=source.default_currency,
                        website_url=source.website_url,
                        effective_date=context.update_time.strftime("%Y-%m-%d"),
                        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                        is_history=0,
                    )
                )
    return records


def _as_list(value: str) -> list[str]:
    parsed = json.loads(value)
    if isinstance(parsed, list):
        return [str(item) for item in parsed]
    return [str(parsed)]


def _yuan_price(value: str) -> float | None:
    match = re.search(r"[¥￥]\s*(\d+(?:\.\d+)?)", value)
    return float(match.group(1)) if match else None


def _at(values: list[str], index: int) -> str:
    return values[index] if index < len(values) else ""


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
