from __future__ import annotations

import json
import re
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup

from llm_pricing.collectors.common import (
    image_record,
    infer_model_type,
    parse_price,
    token_record,
)
from llm_pricing.http import fetch_text, post_json
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext

PROVIDERS = "字节跳动|深度求索|月之暗面|智谱AI"

TOKEN_ROW_PATTERN = re.compile(
    rf"(?:{PROVIDERS})\s+"
    r"(?P<model>.+?)\s+"
    r"(?P<condition>输入长度[\[\(][^\s]+|[0-9]+[kKmM]|[-—])\s+"
    r"(?P<service>批量推理（输入）|批量推理（输出）|推理（输入）|推理（输出）|推理服务)\s+"
    r"(?P<price>\d+(?:\.\d+)?)"
)
VISUAL_ROW_PATTERN = re.compile(
    rf"(?:{PROVIDERS})\s+"
    r"(?P<model>Doubao-[^\s]+(?:（[^）]+）)?)\s+"
    r"(?P<price>\d+(?:\.\d+)?)\s+"
    r"(?P<unit>千tokens|次)"
)
CHAR_ROW_PATTERN = re.compile(
    rf"(?:{PROVIDERS})\s+"
    r"(?P<model>[^\s]+大模型)\s+"
    r"推理服务\s+"
    r"(?P<price>\d+(?:\.\d+)?)\s+"
)


class VolcengineVolcengineCollector:
    name = "volcengine_volcengine"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        records = _parse_records(_visible_text(html), source, context)
        if not records:
            records = _parse_loader_records(source, context)
        return [record for record in records if _has_price(record)]


def _visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    return " ".join(soup.get_text(" ", strip=True).split())


def _parse_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    token_records = _token_records(text, source, context)
    return [
        *token_records,
        *_visual_records(text, source, context),
        *_char_records(text, source, context),
    ]


def _parse_loader_records(
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    template, template_code = _load_template(source, context)
    if not template:
        return []

    api_payload = _load_price_tables(source, context, template_code)
    price_lookup = _price_lookup(api_payload)
    records: list[PriceRecord] = []
    for field in template.get("Fields", {}).values():
        if field.get("Type") != "Table":
            continue
        records.extend(_api_price_table_records(field, price_lookup, source, context))
        records.extend(_enum_price_table_records(field, source, context))
    return records


def _load_template(
    source: ChannelSource,
    context: RunContext,
) -> tuple[dict[str, object], str]:
    html = fetch_text(_loader_url(source.website_url), context.timeout_seconds)
    try:
        payload = json.loads(html)
        ssr_template = payload["ssrTemplate"]
        template = json.loads(ssr_template["Template"])
        template_code = str(ssr_template.get("TemplateCode") or "")
    except (KeyError, TypeError, json.JSONDecodeError):
        return {}, ""
    return template if isinstance(template, dict) else {}, template_code


def _load_price_tables(
    source: ChannelSource,
    context: RunContext,
    template_code: str,
) -> dict[str, object]:
    if not template_code:
        return {}
    merged: list[object] = []
    for product in ("ark_bd", "ark_subscription"):
        try:
            payload = post_json(
                _pricing_api_url(source.website_url),
                {"TemplateCode": template_code, "Product": product},
                context.timeout_seconds,
            )
        except Exception:
            continue
        tables = payload.get("Result", {}).get("TableList", [])
        if isinstance(tables, list):
            merged.extend(tables)
    return {"Result": {"TableList": merged}}


def _loader_url(url: str) -> str:
    parts = urlsplit(url)
    query = (
        "tab=1&product=ark_subscription"
        "&__loader=__ssr_without_user/pricing/page"
        "&__ssrDirect=true"
    )
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def _pricing_api_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            "/anonymous-api/trade/price",
            "Action=GetTable&Version=2020-01-01",
            "",
        )
    )


def _price_lookup(payload: dict[str, object]) -> dict[str, float]:
    tables = payload.get("Result", {}).get("TableList", [])
    if not isinstance(tables, list):
        return {}
    prices: dict[str, float] = {}
    for table in tables:
        if not isinstance(table, dict):
            continue
        rows = table.get("Rows")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            charge_item_code = str(row.get("ChargeItemCode") or "")
            if not charge_item_code:
                continue
            price_info = row.get("PriceInfoList")
            if not isinstance(price_info, list) or not price_info:
                continue
            first_price = price_info[0]
            if not isinstance(first_price, dict):
                continue
            price = parse_price(str(first_price.get("Price") or ""))
            if price is not None:
                prices[charge_item_code] = price
    return prices


def _api_price_table_records(
    field: dict[str, object],
    price_lookup: dict[str, float],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    columns = field.get("Columns")
    if not isinstance(columns, list):
        return []
    model_column = _table_column(columns, "模型")
    price_column = _table_column(columns, "定价")
    if model_column is None or price_column is None:
        return []
    models = model_column.get("Data")
    if not isinstance(models, list):
        return []

    price_title = str(price_column.get("Title", ""))
    enum_columns = _enum_columns(columns)
    if "元/张" in price_title:
        return _api_image_records(models, price_lookup, enum_columns, source, context)
    if "元/万字符" in price_title:
        return _api_char_records(models, price_lookup, enum_columns, source, context)
    if "元/千tokens" not in price_title:
        return []
    return _api_token_records(models, price_lookup, enum_columns, source, context)


def _api_token_records(
    models: list[object],
    price_lookup: dict[str, float],
    enum_columns: list[dict[str, object]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    grouped: dict[tuple[str, str, str], dict[str, float | str]] = {}
    for index, item in enumerate(models):
        if not isinstance(item, dict):
            continue
        price = _price_for_item(item, price_lookup)
        if price is None:
            continue
        model_name = _model_name(item)
        if not model_name:
            continue
        enum_values = _enum_values(enum_columns, index)
        item_text = _item_text(item)
        field_name = _token_price_field(item_text)
        condition = _api_token_bill_condition(item_text, enum_values, field_name)
        traffic_type = _api_traffic_type(item_text, enum_values)
        key = (model_name, condition, traffic_type)
        row = grouped.setdefault(
            key,
            {
                "model_name": model_name,
                "condition": condition,
                "traffic_type": traffic_type,
            },
        )
        normalized_price = price * 1000
        existing = row.get(field_name)
        if isinstance(existing, float) and existing != normalized_price:
            raise ValueError(
                "火山引擎同一计费项解析出多个价格: "
                f"{model_name}/{condition}/{traffic_type}/{field_name}"
            )
        row[field_name] = normalized_price

    return [
        token_record(
            source,
            context,
            model_name=str(row["model_name"]),
            model_type=_model_type(str(row["model_name"])),
            bill_condition=str(row["condition"]),
            traffic_type=str(row["traffic_type"]),
            input_token_price=_optional_float(row.get("input_token_price")),
            output_token_price=_optional_float(row.get("output_token_price")),
            cache_read_price=_optional_float(row.get("cache_read_price")),
            cache_creation_price=_optional_float(row.get("cache_creation_price")),
            input_audio_price=_optional_float(row.get("input_audio_price")),
        )
        for row in grouped.values()
    ]


def _api_image_records(
    models: list[object],
    price_lookup: dict[str, float],
    enum_columns: list[dict[str, object]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for index, item in enumerate(models):
        if not isinstance(item, dict):
            continue
        price = _price_for_item(item, price_lookup)
        model_name = _model_name(item)
        if price is None or not model_name:
            continue
        records.append(
            image_record(
                source,
                context,
                model_name=model_name,
                price=price,
                bill_condition=_api_bill_condition(_enum_values(enum_columns, index)),
            )
        )
    return records


def _api_char_records(
    models: list[object],
    price_lookup: dict[str, float],
    enum_columns: list[dict[str, object]],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for index, item in enumerate(models):
        if not isinstance(item, dict):
            continue
        price = _price_for_item(item, price_lookup)
        model_name = _model_name(item)
        if price is None or not model_name:
            continue
        records.append(
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name=model_name,
                model_type=_model_type(model_name),
                bill_type="按输入字符长度(万)",
                bill_condition=_api_bill_condition(_enum_values(enum_columns, index)),
                traffic_type="standard",
                char_input_price=price,
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.strftime("%Y-%m-%d"),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        )
    return records


def _enum_columns(columns: list[object]) -> list[dict[str, object]]:
    return [
        column
        for column in columns
        if isinstance(column, dict)
        and column.get("Type") == "enum"
        and isinstance(column.get("Data"), list)
    ]


def _enum_values(
    enum_columns: list[dict[str, object]],
    index: int,
) -> dict[str, str]:
    values: dict[str, str] = {}
    for column in enum_columns:
        title = str(column.get("Title", "")).strip()
        data = column.get("Data")
        if not title or not isinstance(data, list):
            continue
        value = _table_value(data, index)
        if value:
            values[title] = value
    return values


def _price_for_item(item: dict[str, object], price_lookup: dict[str, float]) -> float | None:
    charge_item_code = str(item.get("ChargeItemCode") or "")
    return price_lookup.get(charge_item_code)


def _model_name(item: dict[str, object]) -> str:
    return str(
        item.get("ConfigurationName")
        or item.get("DisplayName")
        or item.get("ConfigurationCode")
        or item.get("Name")
        or ""
    ).strip()


def _item_text(item: dict[str, object]) -> str:
    parts = [
        str(item.get("ChargeItemCode") or ""),
        str(item.get("DisplayName") or ""),
        str(item.get("Name") or ""),
    ]
    return " ".join(parts).lower()


def _api_traffic_type(item_text: str, enum_values: dict[str, str]) -> str:
    if "batch" in item_text or "批量" in item_text:
        return "batch"
    if "realtime" in item_text or "在线" in item_text:
        return "standard"
    fallback = " ".join(enum_values.values()).lower()
    return "batch" if "batch" in fallback or "批量" in fallback else "standard"


def _token_price_field(service_text: str) -> str:
    if "kvcache_hit" in service_text or "kvcache_audio_hit" in service_text:
        return "cache_read_price"
    if "缓存命中" in service_text:
        return "cache_read_price"
    if "kvcache_storage" in service_text or "缓存存储" in service_text:
        return "cache_creation_price"
    has_audio_input = "audio_input" in service_text or (
        "输入" in service_text
        and "含音频" in service_text
        and "不含音频" not in service_text
    )
    if has_audio_input:
        return "input_audio_price"
    if "output" in service_text or "输出" in service_text or "completion" in service_text:
        return "output_token_price"
    return "input_token_price"


def _api_token_bill_condition(
    item_text: str,
    enum_values: dict[str, str],
    field_name: str,
) -> str:
    if field_name == "cache_creation_price":
        return "缓存存储"

    parts: list[str] = []
    context = _item_context_condition(item_text)
    if context == "default":
        context = _enum_context_condition(enum_values)
    if context != "default":
        parts.append(context)

    if field_name == "cache_read_price":
        if "不含音频" in item_text:
            parts.append("缓存类型: 不含音频")
        elif "含音频" in item_text or "kvcache_audio_hit" in item_text:
            parts.append("缓存类型: 含音频")

    if "embedding-vision" in item_text:
        if "图像输入" in item_text or "inference-image" in item_text:
            parts.append("输入类型: 图像")
        elif "文本输入" in item_text or "inference-prompt" in item_text:
            parts.append("输入类型: 文本")

    if "seedance" in item_text:
        if "不含视频" in item_text or "non_video" in item_text:
            parts.append("推理方式: 不含视频")
        elif "含视频" in item_text or "video_in" in item_text:
            parts.append("推理方式: 含视频")
        resolution = _item_resolution(item_text)
        if resolution:
            parts.append(f"分辨率: {resolution}")

    return "; ".join(dict.fromkeys(parts)) or "default"


def _item_context_condition(item_text: str) -> str:
    match = re.search(r"(?:^|[_-])(32|128|256)k(?:[_-]|在线|批量|输入|输出)", item_text)
    if not match:
        return "default"
    upper = int(match.group(1))
    if upper == 32:
        return "输入tokens>=0且<=32k"
    if upper == 128:
        return "输入tokens>32k且<=128k"
    return "输入tokens>128k且<=256k"


def _enum_context_condition(enum_values: dict[str, str]) -> str:
    for title in ("上下文长度", "最长输入长度"):
        value = enum_values.get(title)
        if value:
            return _context_condition(value)
    return "default"


def _item_resolution(item_text: str) -> str:
    match = re.search(r"(480p/720p|1080p|4k)", item_text)
    return match.group(1).upper() if match else ""


def _api_bill_condition(enum_values: dict[str, str]) -> str:
    parts: list[str] = []
    for title, value in enum_values.items():
        if title in {"模型提供方", "免费额度"}:
            continue
        if title == "上下文长度":
            condition = _context_condition(value)
            if condition != "default":
                parts.append(condition)
            continue
        if title == "最长输入长度":
            condition = _context_condition(value)
            if condition != "default":
                parts.append(condition)
            continue
        if title.startswith("服务类型") and ("输入" in value or "输出" in value):
            continue
        ignored_values = {
            "在线推理",
            "批量推理",
            "推理服务",
            "单次输入",
            "单次输出",
            "推理（输入）",
            "推理（输出）",
        }
        if value in ignored_values:
            continue
        parts.append(f"{title}: {value}")
    return "; ".join(dict.fromkeys(parts)) or "default"


def _context_condition(value: str) -> str:
    normalized = value.strip().lower()
    if normalized in {"", "-", "—"}:
        return "default"
    match = re.match(r"0-(\d+)([km])", normalized)
    if match:
        return f"输入tokens>=0且<={match.group(1)}{match.group(2)}"
    match = re.match(r"(\d+)-(\d+)([km])", normalized)
    if match:
        return f"输入tokens>{match.group(1)}{match.group(3)}且<={match.group(2)}{match.group(3)}"
    match = re.match(r"(\d+)([km])", normalized)
    if match:
        return f"输入tokens<={match.group(1)}{match.group(2)}"
    return f"输入tokens: {value}"


def _enum_price_table_records(
    field: dict[str, object],
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    columns = field.get("Columns")
    if not isinstance(columns, list):
        return []
    model_column = _table_column(columns, "模型")
    service_column = _table_column(columns, "服务类型")
    price_column = _table_column(columns, "定价")
    if model_column is None or price_column is None:
        return []
    if "元/万字符" not in str(price_column.get("Title", "")):
        return []
    prices = price_column.get("Data")
    models = model_column.get("Data")
    services = service_column.get("Data") if service_column else None
    if not isinstance(prices, list) or not isinstance(models, list):
        return []
    records: list[PriceRecord] = []
    for index, raw_price in enumerate(prices):
        model_name = _table_value(models, index)
        price = parse_price(str(raw_price))
        if not model_name or price is None:
            continue
        service = _table_value(services, index) if isinstance(services, list) else "default"
        records.append(
            PriceRecord(
                vendor_name=source.vendor_name,
                channel_name=source.channel_name,
                model_name=model_name,
                model_type=_model_type(model_name),
                bill_type="按输入字符长度(万)",
                bill_condition=service or "default",
                traffic_type="standard",
                char_input_price=price,
                currency=source.default_currency,
                website_url=source.website_url,
                effective_date=context.update_time.strftime("%Y-%m-%d"),
                update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                is_history=0,
            )
        )
    return records


def _table_column(columns: list[object], title: str) -> dict[str, object] | None:
    for column in columns:
        if isinstance(column, dict) and str(column.get("Title", "")).strip() == title:
            return column
    for column in columns:
        if isinstance(column, dict) and title in str(column.get("Title", "")):
            return column
    return None


def _table_value(values: list[object], index: int) -> str:
    if index >= len(values):
        return ""
    value = values[index]
    if isinstance(value, dict):
        return str(
            value.get("DisplayName")
            or value.get("ConfigurationName")
            or value.get("Name")
            or ""
        )
    return str(value)


def _token_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    grouped: dict[tuple[str, str, str], dict[str, float | str]] = {}
    for match in TOKEN_ROW_PATTERN.finditer(text):
        model_name = _base_model_name(match.group("model"))
        condition = _condition(match.group("condition"))
        service = match.group("service")
        traffic_type = "batch" if "批量" in service else "standard"
        key = (model_name, condition, traffic_type)
        grouped.setdefault(
            key,
            {
                "model_name": model_name,
                "condition": condition,
                "traffic_type": traffic_type,
            },
        )
        price = _per_million_price(match.group("price"))
        if "输出" in service:
            grouped[key]["output_token_price"] = price
        else:
            grouped[key]["input_token_price"] = price

    return [
        token_record(
            source,
            context,
            model_name=str(row["model_name"]),
            model_type=_model_type(str(row["model_name"])),
            bill_condition=str(row["condition"]),
            traffic_type=str(row["traffic_type"]),
            input_token_price=_optional_float(row.get("input_token_price")),
            output_token_price=_optional_float(row.get("output_token_price")),
        )
        for row in grouped.values()
    ]


def _visual_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "视觉大模型", "语音大模型")
    records: list[PriceRecord] = []
    for match in VISUAL_ROW_PATTERN.finditer(segment):
        model_name = match.group("model")
        price = _per_million_price(match.group("price"))
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type=_model_type(model_name),
                bill_condition="default",
                output_token_price=price,
            )
        )
    return records


def _char_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "语音大模型", "向量模型")
    records: list[PriceRecord] = []
    for match in CHAR_ROW_PATTERN.finditer(segment):
        price = parse_price(match.group("price"))
        if price is not None:
            records.append(
                PriceRecord(
                    vendor_name=source.vendor_name,
                    channel_name=source.channel_name,
                    model_name=match.group("model"),
                    model_type="音频",
                    bill_type="按输入字符长度(万)",
                    bill_condition="default",
                    traffic_type="standard",
                    char_input_price=price,
                    currency=source.default_currency,
                    website_url=source.website_url,
                    effective_date=context.update_time.strftime("%Y-%m-%d"),
                    update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                    is_history=0,
                )
            )
    return records


def _base_model_name(value: str) -> str:
    value = re.sub(r"（(?:\d+[kKmM]?|输入长度[^）]+)?(?:批量)?(?:输入|输出)）$", "", value)
    value = re.sub(
        r"\((?:\d+[kKmM]?|input_length[^)]+)?(?:批量|batch)?(?:输入|输出|input|output)\)$",
        "",
        value,
    )
    return value.strip()


def _condition(value: str) -> str:
    if value in {"-", "—"}:
        return "default"
    match = re.match(r"输入长度([\[\(])(\d+),(\d+)([\]\)])", value)
    if match:
        left_op = ">=" if match.group(1) == "[" else ">"
        right_op = "<=" if match.group(4) == "]" else "<"
        return f"输入tokens{left_op}{match.group(2)}且{right_op}{match.group(3)}k"
    return f"输入tokens<={value.lower()}"


def _per_million_price(value: str) -> float | None:
    price = parse_price(value)
    return price * 1000 if price is not None else None


def _model_type(model_name: str) -> str:
    lower = model_name.lower()
    if "seedance" in lower:
        return "视频"
    if "seedream" in lower or "seededit" in lower:
        return "生图"
    if "语音" in model_name or "声音" in model_name or "audio" in lower:
        return "音频"
    return infer_model_type(model_name, "多模态")


def _between(text: str, start_marker: str, end_marker: str) -> str:
    start = text.find(start_marker)
    if start < 0:
        return ""
    end = text.find(end_marker, start + len(start_marker))
    return text[start:end] if end >= 0 else text[start:]


def _optional_float(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
