from __future__ import annotations

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.collectors.common import clean_text, infer_model_type
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext
from llm_pricing.parsers import parse_optional_price, parse_price_per_million


class OpenAIOpenAICollector:
    name = "openai_openai"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        records: list[PriceRecord] = []
        for table in soup.find_all("table"):
            if isinstance(table, Tag):
                records.extend(_parse_table(table, source, context))
        return [record for record in records if _has_price(record)]


def _parse_table(
    table: Tag,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    rows = _rows(table)
    header_index = _header_index(rows)
    if header_index is None:
        return []

    header = [_normalize_header(cell) for cell in rows[header_index]]
    data_rows = rows[header_index + 1 :]
    traffic_type = _traffic_type(table)
    records: list[PriceRecord] = []

    current_group: str | None = None
    current_model: str | None = None
    current_video_model: str | None = None
    for cells in data_rows:
        if not cells:
            continue
        if _is_context_token_table(header, cells):
            records.extend(
                _context_records(cells, header, source, context, traffic_type)
            )
        elif _is_model_size_video_table(header, cells):
            model, record = _video_record(
                cells,
                current_video_model,
                source,
                context,
                traffic_type,
            )
            current_video_model = model
            if record is not None:
                records.append(record)
        elif _is_category_token_table(header, cells):
            group, record = _category_token_record(
                cells,
                current_group,
                source,
                context,
                traffic_type,
            )
            current_group = group
            if record is not None:
                records.append(record)
        elif _is_modality_token_table(header, cells):
            model, record = _modality_token_record(
                cells,
                current_model,
                source,
                context,
                traffic_type,
            )
            current_model = model
            if record is not None:
                records.append(record)
        elif _is_training_token_table(header, cells):
            record = _training_token_record(cells, source, context, traffic_type)
            if record is not None:
                records.append(record)
        elif _is_use_case_token_table(header, cells):
            record = _use_case_token_record(cells, source, context, traffic_type)
            if record is not None:
                records.append(record)
        elif _is_rich_token_table(header, cells):
            record = _rich_token_record(header, cells, source, context, traffic_type)
            if record is not None:
                records.append(record)
        elif _is_simple_token_table(header, cells):
            record = _simple_token_record(cells, source, context, traffic_type)
            if record is not None:
                records.append(record)

    return records


def _rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"])]
        if cells:
            rows.append(cells)
    return rows


def _header_index(rows: list[list[str]]) -> int | None:
    for index, row in enumerate(rows[:3]):
        lowered = [_normalize_header(cell) for cell in row]
        if "model" in lowered:
            return index
    return None


def _traffic_type(table: Tag) -> str:
    pane = table.find_parent(attrs={"data-content-switcher-pane": "true"})
    if not pane:
        return "standard"
    value = pane.get("data-value")
    if value in {"standard", "batch", "priority", "flex"}:
        return str(value)
    return "standard"


def _normalize_header(value: str) -> str:
    return value.strip().lower()


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _is_context_token_table(header: list[str], cells: list[str]) -> bool:
    return len(cells) >= 7 and header.count("input") >= 2 and "cached input" in header


def _is_simple_token_table(header: list[str], cells: list[str]) -> bool:
    return header[:3] == ["model", "input", "output"] and len(cells) >= 3


def _is_rich_token_table(header: list[str], cells: list[str]) -> bool:
    return (
        len(header) >= 4
        and header[0] == "model"
        and header.count("input") == 1
        and "output" in header
        and len(cells) >= len(header)
    )


def _is_category_token_table(header: list[str], cells: list[str]) -> bool:
    expected = ["category", "model", "input", "cached input", "output"]
    return header[:5] == expected and len(cells) >= 4


def _is_modality_token_table(header: list[str], cells: list[str]) -> bool:
    return (
        len(header) >= 5
        and header[0] == "model"
        and header[1] == "modality"
        and header[2] == "input"
        and header[3] == "cached input"
    )


def _is_model_size_video_table(header: list[str], cells: list[str]) -> bool:
    expected = ["model", "size", "portrait", "landscape", "price per second"]
    return header[:5] == expected and len(cells) >= 4


def _is_training_token_table(header: list[str], cells: list[str]) -> bool:
    expected = ["model", "training", "input", "cached input", "output"]
    return header[:5] == expected and len(cells) >= 5


def _is_use_case_token_table(header: list[str], cells: list[str]) -> bool:
    expected = ["model", "use case", "input", "output", "estimated cost"]
    return header[:5] == expected and len(cells) >= 4


def _context_records(
    cells: list[str],
    header: list[str],
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> list[PriceRecord]:
    model_name = cells[0]
    group_width = (len(header) - 1) // 2
    return [
        _token_record_from_header_group(
            source,
            context,
            model_name,
            traffic_type,
            condition,
            header,
            cells,
            start,
            start + group_width,
        )
        for condition, start in (
            ("短上下文", 1),
            ("长上下文", 1 + group_width),
        )
    ]


def _rich_token_record(
    header: list[str],
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> PriceRecord:
    return _token_record_from_header_group(
        source,
        context,
        cells[0],
        traffic_type,
        "default",
        header,
        cells,
        1,
        len(header),
    )


def _token_record_from_header_group(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    traffic_type: str,
    condition: str,
    header: list[str],
    cells: list[str],
    start: int,
    end: int,
) -> PriceRecord:
    values = {
        header[index]: parse_optional_price(cells[index])
        for index in range(start, min(end, len(header), len(cells)))
    }
    return _token_record(
        source,
        context,
        model_name=model_name,
        traffic_type=traffic_type,
        bill_condition=condition,
        input_token_price=values.get("input"),
        cache_read_price=values.get("cached input"),
        cache_creation_price=values.get("cache writes"),
        output_token_price=values.get("output"),
    )


def _simple_token_record(
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> PriceRecord | None:
    return _token_record(
        source,
        context,
        model_name=cells[0],
        traffic_type=traffic_type,
        bill_condition="default",
        input_token_price=parse_optional_price(cells[1]),
        output_token_price=parse_optional_price(cells[2]),
    )


def _category_token_record(
    cells: list[str],
    current_group: str | None,
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> tuple[str | None, PriceRecord | None]:
    if len(cells) >= 5:
        group, model_name, input_price, cached_price, output_price = cells[:5]
    elif current_group and len(cells) >= 4:
        group = current_group
        model_name, input_price, cached_price, output_price = cells[:4]
    else:
        return current_group, None
    return group, _token_record(
        source,
        context,
        model_name=model_name,
        traffic_type=traffic_type,
        bill_condition=_human_condition(group),
        input_token_price=parse_optional_price(input_price),
        cache_read_price=parse_optional_price(cached_price),
        output_token_price=parse_optional_price(output_price),
    )


def _modality_token_record(
    cells: list[str],
    current_model: str | None,
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> tuple[str | None, PriceRecord | None]:
    if len(cells) >= 5:
        model_name, modality, input_price, cached_price, output_price = cells[:5]
    elif current_model and len(cells) >= 4:
        model_name = current_model
        modality, input_price, cached_price, output_price = cells[:4]
    else:
        return current_model, None
    if modality.lower() == "audio" and "/ minute" in output_price.lower():
        return model_name, _audio_duration_record(
            source,
            context,
            model_name=model_name,
            traffic_type=traffic_type,
            bill_condition=_human_condition(modality),
            audio_duration_price=parse_price_per_million(output_price),
        )
    input_price_value = parse_optional_price(input_price)
    is_audio = modality.lower() == "audio"
    return model_name, _token_record(
        source,
        context,
        model_name=model_name,
        model_type=_model_type_for_model(model_name, modality),
        traffic_type=traffic_type,
        bill_condition=_human_condition(modality),
        input_token_price=None if is_audio else input_price_value,
        input_audio_price=input_price_value if is_audio else None,
        cache_read_price=parse_optional_price(cached_price),
        output_token_price=parse_optional_price(output_price),
    )


def _audio_duration_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    traffic_type: str,
    bill_condition: str,
    audio_duration_price: float,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type="音频",
        bill_type="按音频生成时长(分钟)",
        bill_condition=bill_condition or "default",
        traffic_type=traffic_type,
        audio_duration_price=audio_duration_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _training_token_record(
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> PriceRecord | None:
    return _token_record(
        source,
        context,
        model_name=cells[0],
        model_type="微调",
        traffic_type=traffic_type,
        bill_condition="微调模型推理",
        input_token_price=parse_optional_price(cells[2]),
        cache_read_price=parse_optional_price(cells[3]),
        output_token_price=parse_optional_price(cells[4]),
    )


def _use_case_token_record(
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> PriceRecord | None:
    return _token_record(
        source,
        context,
        model_name=cells[0],
        model_type="音频",
        traffic_type=traffic_type,
        bill_condition=_human_condition(cells[1]),
        input_token_price=parse_optional_price(cells[2]),
        output_token_price=parse_optional_price(cells[3]),
    )


def _human_condition(value: str | None) -> str:
    normalized = clean_text(value or "").lower()
    labels = {
        "text": "模态: 文本",
        "audio": "模态: 音频",
        "image": "模态: 图片",
        "chatgpt": "用途: ChatGPT",
        "computer use": "用途: 计算机操作",
        "deep research": "用途: 深度研究",
        "codex": "用途: 编码",
        "transcription": "用途: 语音转写",
    }
    return labels.get(normalized, value or "default")


def _video_record(
    cells: list[str],
    current_model: str | None,
    source: ChannelSource,
    context: RunContext,
    traffic_type: str,
) -> tuple[str | None, PriceRecord | None]:
    if len(cells) >= 5:
        model_name, size, _portrait, _landscape, price = cells[:5]
    elif current_model and len(cells) >= 4:
        model_name = current_model
        size, _portrait, _landscape, price = cells[:4]
    else:
        return current_model, None
    return model_name, PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=f"{model_name} {size}",
        model_type="视频",
        bill_type="按视频生成时长(秒)",
        bill_condition="default",
        traffic_type=traffic_type,
        video_duration_price=parse_price_per_million(price),
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _token_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    traffic_type: str,
    bill_condition: str,
    input_token_price: float | None = None,
    output_token_price: float | None = None,
    cache_read_price: float | None = None,
    cache_creation_price: float | None = None,
    input_audio_price: float | None = None,
    model_type: str = "多模态",
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=infer_model_type(model_name, model_type),
        bill_type="按输入输出tokens(百万)",
        bill_condition=bill_condition,
        traffic_type=traffic_type,
        input_token_price=input_token_price,
        output_token_price=output_token_price,
        cache_read_price=cache_read_price,
        cache_creation_price=cache_creation_price,
        input_audio_price=input_audio_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _model_type_for_modality(modality: str) -> str:
    lower = modality.lower()
    if "audio" in lower:
        return "音频"
    if "image" in lower:
        return "生图"
    return "多模态"


def _model_type_for_model(model_name: str, modality: str) -> str:
    normalized = model_name.lower()
    if normalized.startswith("gpt-image"):
        return "生图"
    if any(marker in normalized for marker in ("transcribe", "tts", "whisper", "translate")):
        return "音频"
    if "realtime" in normalized:
        return "多模态"
    return _model_type_for_modality(modality)


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
