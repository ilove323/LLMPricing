from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import infer_model_type
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext

MODEL_HEADING_PREFIXES = ("Gemini", "Imagen", "Veo", "Lyria", "Gemma")


class GoogleGoogleCollector:
    name = "google_google"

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
    paid_index = _paid_column_index(header)
    if paid_index is None:
        return []

    model_name = _model_heading(table)
    traffic_type = _traffic_type(table)
    joined_header = " ".join(header)
    if "per second" in joined_header or "美元/秒" in joined_header:
        return _video_records(rows[1:], paid_index, model_name, source, context, traffic_type)
    if (
        "per 1m tokens" in joined_header
        or "per 1m token" in joined_header
        or "100 万个 token" in joined_header
    ):
        return _token_records(rows[1:], paid_index, model_name, source, context, traffic_type)
    if _looks_like_image_table(model_name, rows, paid_index, header):
        return _image_records(rows[1:], paid_index, model_name, source, context, traffic_type)
    return []


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _paid_column_index(header: list[str]) -> int | None:
    for index, value in enumerate(header):
        if "paid tier" in value or value.startswith("paid"):
            return index
    return len(header) - 1 if len(header) >= 2 else None


def _traffic_type(table: Tag) -> str:
    for heading in table.find_all_previous(["h2", "h3", "h4"], limit=12):
        raw_text = _clean_text(heading.get_text(" ", strip=True))
        text = raw_text.lower()
        if raw_text.startswith(MODEL_HEADING_PREFIXES):
            break
        if text in {"standard", "标准"}:
            return "standard"
        if text in {"batch", "批量"}:
            return "batch"
        if text == "flex":
            return "flex"
        if text in {"priority", "优先级"}:
            return "priority"
    return "standard"


def _model_heading(table: Tag) -> str:
    ignored = {
        "standard",
        "batch",
        "flex",
        "priority",
        "free",
        "paid",
        "enterprise",
        "标准",
        "批量",
        "优先级",
        "免费",
        "付费",
        "企业",
    }
    for heading in table.find_all_previous(["h1", "h2", "h3", "h4"], limit=24):
        text = _clean_text(heading.get_text(" ", strip=True))
        if not text or text.lower() in ignored:
            continue
        if text.startswith(MODEL_HEADING_PREFIXES):
            return text
    return "Google Gemini API"


def _looks_like_image_table(
    model_name: str,
    rows: list[list[str]],
    paid_index: int,
    header: list[str],
) -> bool:
    if "per image" in " ".join(header):
        return True
    if "美元/张图片" in " ".join(header):
        return True
    if "imagen" in model_name.lower():
        return any("image" in _cell(cells, 0).lower() for cells in rows[1:])
    return any("per image" in _cell(cells, paid_index).lower() for cells in rows[1:])


def _token_records(
    rows: list[list[str]],
    paid_index: int,
    model_name: str,
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> list[PriceRecord]:
    input_prices: list[float] = []
    input_audio_prices: list[float] = []
    output_prices: list[float] = []
    cache_read_prices: list[float] = []
    image_price_rows: list[tuple[str, list[float]]] = []
    for cells in rows:
        raw_label = _cell(cells, 0)
        label = raw_label.lower()
        paid_value = _cell(cells, paid_index)
        if label.startswith("input price") or label.startswith("输入价格"):
            input_prices, input_audio_prices = _input_prices(paid_value)
        elif label.startswith("output price") or label.startswith("输出价格"):
            if "per image" in paid_value.lower():
                output_prices = _token_output_prices(paid_value)
                image_price_rows.append((raw_label, _image_prices_from_token_output(paid_value)))
            else:
                output_prices = _contextual_prices(paid_value)
        elif label.startswith("上下文缓存价格") or label.startswith("context cache"):
            cache_read_prices = _contextual_prices(paid_value)

    if not input_prices and not output_prices and not cache_read_prices and not image_price_rows:
        return []

    conditions = _conditions(max(len(input_prices), len(output_prices), len(cache_read_prices)))
    records: list[PriceRecord] = []
    if input_prices or output_prices or cache_read_prices:
        for index, condition in enumerate(conditions):
            records.append(
                _record(
                    source,
                    context,
                    model_name=model_name,
                    model_type=infer_model_type(model_name),
                    bill_type="按输入输出tokens(百万)",
                    bill_condition=condition,
                    traffic_type=traffic_type,
                    input_token_price=_price_at(input_prices, index),
                    input_audio_price=_price_at(input_audio_prices, index),
                    output_token_price=_price_at(output_prices, index),
                    cache_read_price=_price_at(cache_read_prices, index),
                )
            )
    for label, image_prices in image_price_rows:
        for index, price in enumerate(image_prices):
            records.append(
                _record(
                    source,
                    context,
                    model_name=model_name,
                    model_type="生图",
                    bill_type="按图片生成数量(张)",
                    bill_condition=_image_output_condition(label, index, len(image_prices)),
                    traffic_type=traffic_type,
                    image_gen_price=price,
                )
            )
    return records


def _image_records(
    rows: list[list[str]],
    paid_index: int,
    model_name: str,
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        paid_value = _cell(cells, paid_index)
        price = _first_price(paid_value)
        if price is None:
            continue
        records.append(
            _record(
                source,
                context,
                model_name=model_name,
                model_type="生图",
                bill_type="按图片生成数量(张)",
                bill_condition=_condition_from_label(_cell(cells, 0)),
                traffic_type=traffic_type,
                image_gen_price=price,
            )
        )
    return records


def _video_records(
    rows: list[list[str]],
    paid_index: int,
    model_name: str,
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for cells in rows:
        price_variants = _video_price_variants(_cell(cells, paid_index))
        if not price_variants:
            continue
        row_label = _cell(cells, 0)
        if row_label.strip().lower() in {"视频价格", "video price", "price"}:
            row_model_name = model_name
            bill_condition = _condition_from_label(row_label)
        else:
            row_model_name, bill_condition = _video_model_and_condition(
                row_label or model_name
            )
        for price, size in price_variants:
            display_name = f"{row_model_name} {size}" if size else row_model_name
            records.append(
                _record(
                    source,
                    context,
                    model_name=display_name,
                    model_type="视频",
                    bill_type="按视频生成时长(秒)",
                    bill_condition=bill_condition,
                    traffic_type=traffic_type,
                    video_duration_price=price,
                )
            )
    return records


def _video_model_and_condition(value: str) -> tuple[str, str]:
    match = re.match(
        r"^(?P<model>Veo\s+[0-9.]+(?:\s+(?:Fast|Standard|Lite))?)\s+"
        r"(?P<condition>视频.*|video.*)$",
        value,
        flags=re.I,
    )
    if match is None:
        return value, "default"
    return match.group("model"), _condition_from_label(match.group("condition"))


def _video_price_variants(value: str) -> list[tuple[float, str]]:
    variants: list[tuple[float, str]] = []
    for match in re.finditer(
        r"\$?\s*(?P<price>\d+(?:\.\d+)?)\s*(?:美元)?\s*"
        r"[（(](?P<sizes>[^）)]+)[）)]",
        value,
        flags=re.I,
    ):
        sizes = [
            size.replace(" ", "")
            for size in re.findall(
                r"\d+(?:\.\d+)?\s*(?:p|k)",
                match.group("sizes"),
                flags=re.I,
            )
        ]
        variants.extend((float(match.group("price")), size) for size in sizes)
    if variants:
        return variants
    price = _first_price(value)
    return [(price, "")] if price is not None else []


def _conditions(count: int) -> list[str]:
    if count <= 1:
        return ["default"]
    return ["输入tokens<=200k", "输入tokens>200k"][:count]


def _price_at(prices: list[float], index: int) -> float | None:
    return prices[index] if index < len(prices) else None


def _cell(cells: list[str], index: int) -> str:
    return cells[index] if index < len(cells) else ""


def _prices(value: str) -> list[float]:
    normalized = value.replace(",", "")
    matches = re.findall(r"\$\s*([-+]?\d+(?:\.\d+)?)|([-+]?\d+(?:\.\d+)?)\s*美元", normalized)
    return [float(left or right) for left, right in matches]


def _input_prices(value: str) -> tuple[list[float], list[float]]:
    lower = value.lower()
    if ("音频" in value or "audio" in lower) and "提示" not in value and "prompts" not in lower:
        prices = _prices(value)
        return prices[:1], prices[1:2]
    prices = _contextual_prices(value)
    return prices, []


def _contextual_prices(value: str) -> list[float]:
    prices = _prices(value)
    lower = value.lower()
    if "提示" in value or "prompts" in lower:
        return prices[:2]
    return prices[:1]


def _token_output_prices(value: str) -> list[float]:
    lower = value.lower()
    if "(text" not in lower and "text and" not in lower and "文本" not in value:
        return []
    prices = _prices(value)
    return prices[:1]


def _image_prices_from_token_output(value: str) -> list[float]:
    direct_prices = [
        float(match)
        for match in re.findall(
            r"\$\s*([-+]?\d+(?:\.\d+)?)\s+per\s+[^,$]*image",
            value.replace(",", ""),
            flags=re.IGNORECASE,
        )
    ]
    if direct_prices:
        return direct_prices
    prices = _prices(value)
    return prices[-1:] if prices else []


def _first_price(value: str) -> float | None:
    prices = _prices(value)
    return prices[0] if prices else None


def _image_output_condition(label: str, index: int, count: int) -> str:
    base = _condition_from_label(label)
    if count <= 1:
        return base
    return f"{base}_{index + 1}"


def _condition_from_label(label: str) -> str:
    normalized = _clean_text(label)
    return normalized or "default"


def _record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    model_type: str,
    bill_type: str,
    bill_condition: str,
    traffic_type: str,
    input_token_price: float | None = None,
    input_audio_price: float | None = None,
    output_token_price: float | None = None,
    cache_read_price: float | None = None,
    video_duration_price: float | None = None,
    image_gen_price: float | None = None,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type=bill_type,
        bill_condition=bill_condition,
        traffic_type=traffic_type,
        input_token_price=input_token_price,
        input_audio_price=input_audio_price,
        output_token_price=output_token_price,
        cache_read_price=cache_read_price,
        video_duration_price=video_duration_price,
        image_gen_price=image_gen_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
