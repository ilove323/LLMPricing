from __future__ import annotations

import json
import re
from collections.abc import Iterator

from llm_pricing.collectors.common import image_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext

CONFIG_KEY = "kConf_ytech.klingWeb.devModelPageInfo_18n"


class KlingKlingCollector:
    name = "kling_kling"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        config = _pricing_config(html)
        chinese = config.get("zh") if isinstance(config, dict) else None
        if not isinstance(chinese, dict):
            return []

        records = [
            *_structured_image_records(chinese, source, context),
            *_structured_video_records(chinese, source, context),
        ]
        return _dedupe_exact([record for record in records if _has_price(record)])


def _pricing_config(html: str) -> dict[str, object]:
    key_index = html.find(CONFIG_KEY)
    if key_index < 0:
        return {}
    value_index = html.find("=", key_index)
    if value_index < 0:
        return {}
    try:
        value, _ = json.JSONDecoder().raw_decode(html[value_index + 1 :].lstrip())
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _structured_image_records(
    config: dict[str, object],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for section_name in ("newImageApi", "imageApi", "tryOnApi"):
        section = config.get(section_name)
        for title, row in _table_rows(section):
            base_model_name = _row_text(row, "model") or title
            if not base_model_name:
                continue
            prices = _value_list(row.get("price") if "price" in row else row.get("prices"))
            specs = _value_list(row.get("quality") if "quality" in row else row.get("specs"))
            functions = _value_list(
                row.get("function") if "function" in row else row.get("capabilities")
            )
            for index, raw_price in enumerate(prices):
                price_text = _display_text(raw_price)
                price = _yuan_price(price_text)
                if price is None:
                    continue
                function = _display_text(_at_or_first(functions, index))
                model_name = _specific_model_name(base_model_name, function)
                condition = _condition(
                    _at_or_first(specs, index),
                    "" if model_name != base_model_name else function,
                )
                if "/次" in price_text:
                    records.append(
                        _call_record(source, context, model_name, "生图", price, condition)
                    )
                else:
                    records.append(
                        image_record(
                            source,
                            context,
                            model_name=model_name,
                            price=price,
                            bill_condition=condition,
                        )
                    )
    return records


def _structured_video_records(
    config: dict[str, object],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for section_name in ("newVideoApi", "videoApi"):
        section = config.get(section_name)
        for title, row in _table_rows(section):
            model_name = _row_text(row, "model") or _row_text(row, "feature") or title
            if not model_name:
                continue
            functions = _value_list(
                row.get("function") if "function" in row else row.get("capabilities")
            )
            specs = _value_list(row.get("specs") or row.get("spec"))
            resolution_prices = [
                ("720p", row.get("p720")),
                ("1080p", row.get("p1080")),
                ("4K", row.get("p4k")),
            ]
            has_resolution_prices = any(
                value not in (None, "", []) for _, value in resolution_prices
            )
            if has_resolution_prices:
                specific_model_name = _specific_model_name(model_name, "")
                for resolution, raw_values in resolution_prices:
                    for index, raw_price in enumerate(_value_list(raw_values)):
                        records.extend(
                            _video_price_records(
                                source,
                                context,
                                specific_model_name,
                                raw_price,
                                _condition(resolution, _at_or_first(functions, index)),
                                per_second=True,
                            )
                        )
                continue

            prices = _value_list(row.get("prices") or row.get("price"))
            for index, raw_price in enumerate(prices):
                spec = _display_text(_at_or_first(specs, index))
                function = _display_text(_at_or_first(functions, index))
                specific_model_name = _specific_model_name(model_name, function)
                price_text = _display_text(raw_price)
                price = _yuan_price(price_text)
                if price is None:
                    continue
                model_type = _feature_model_type(function)
                condition = _condition(
                    spec,
                    "" if specific_model_name != model_name else function,
                )
                if model_type != "视频" or "调用次数" in spec:
                    records.append(
                        _call_record(
                            source,
                            context,
                            specific_model_name,
                            model_type,
                            price,
                            condition,
                        )
                    )
                    continue
                per_second = "/秒" in price_text or bool(re.search(r"\b1\s*s", spec, re.I))
                records.extend(
                    _video_price_records(
                        source,
                        context,
                        specific_model_name,
                        raw_price,
                        condition,
                        per_second=per_second,
                    )
                )
    return records


def _video_price_records(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    raw_price: object,
    bill_condition: str,
    per_second: bool,
) -> list[PriceRecord]:
    price = _yuan_price(_display_text(raw_price))
    if price is None:
        return []
    values: dict[str, object] = {
        "vendor_name": source.vendor_name,
        "channel_name": source.channel_name,
        "model_name": model_name,
        "model_type": "视频",
        "bill_type": "按视频生成时长(秒)" if per_second else "按视频生成条数(条)",
        "bill_condition": bill_condition,
        "traffic_type": "standard",
        "currency": source.default_currency,
        "website_url": source.website_url,
        "effective_date": context.update_time.strftime("%Y-%m-%d"),
        "update_time": context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        "is_history": 0,
    }
    values["video_duration_price" if per_second else "video_count_price"] = price
    return [PriceRecord(**values)]


def _call_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    model_type: str,
    price: float,
    bill_condition: str,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type="按调用次数(次)",
        bill_condition=bill_condition,
        traffic_type="standard",
        call_count_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _table_rows(value: object, title: str = "") -> Iterator[tuple[str, dict[str, object]]]:
    if isinstance(value, list):
        for item in value:
            yield from _table_rows(item, title)
        return
    if not isinstance(value, dict):
        return

    current_title = str(value.get("title") or title)
    data = value.get("data")
    if isinstance(data, list):
        for row in data:
            if isinstance(row, dict):
                yield current_title, row
    for key, child in value.items():
        if key != "data":
            yield from _table_rows(child, current_title)


def _value_list(value: object) -> list[object]:
    if value is None or value == "":
        return []
    return value if isinstance(value, list) else [value]


def _at_or_first(values: list[object], index: int) -> object:
    if index < len(values):
        return values[index]
    return values[0] if values else ""


def _row_text(row: dict[str, object], key: str) -> str:
    return _display_text(row.get(key)).strip()


def _display_text(value: object) -> str:
    if isinstance(value, dict):
        text = value.get("text")
        return str(text) if text is not None else ""
    return str(value) if value is not None else ""


def _specific_model_name(model_name: str, function: str) -> str:
    if model_name == "功能模型" and function:
        return f"Kling 功能模型-{function}"
    if model_name.lower().startswith(("kling", "kolors")):
        return model_name
    capability = function if model_name in {"其他功能", "其他功能定价"} else model_name
    return f"Kling 功能模型-{capability}"


def _feature_model_type(function: str) -> str:
    if any(marker in function for marker in ("音效", "语音", "音色")):
        return "音频"
    if "人脸识别" in function:
        return "多模态"
    return "视频"


def _condition(*parts: object) -> str:
    values = [_display_text(part).strip() for part in parts]
    conditions = dict.fromkeys(value for value in values if value and value != "-")
    return "; ".join(conditions) or "default"


def _yuan_price(value: str) -> float | None:
    match = re.search(r"[¥￥]\s*(\d+(?:\.\d+)?)", value)
    return float(match.group(1)) if match else None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)


def _dedupe_exact(records: list[PriceRecord]) -> list[PriceRecord]:
    deduped: list[PriceRecord] = []
    seen: set[tuple[object, ...]] = set()
    for record in records:
        key = tuple(record.model_dump().items())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped
