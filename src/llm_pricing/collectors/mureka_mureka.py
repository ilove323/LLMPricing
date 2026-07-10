from __future__ import annotations

import re
from collections import Counter
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from llm_pricing.collectors.common import clean_text, music_count_record, video_count_record
from llm_pricing.http import fetch_text
from llm_pricing.models import (
    PRICE_IDENTITY_FIELDS,
    PRICE_VALUE_FIELDS,
    ChannelSource,
    PriceRecord,
    RunContext,
)


class MurekaMurekaCollector:
    name = "mureka_mureka"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        records = _parse_html(html, source, context)
        if not records:
            records = _parse_pricing_chunk_from_page(html, source, context)
        records = [record for record in records if _has_price(record)]
        if not records:
            raise RuntimeError(
                "Mureka official pricing page did not return parseable music prices"
            )
        return records


def _parse_html(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    text = clean_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    records: list[PriceRecord] = []
    pattern = re.compile(
        r"(?P<condition>Song Generation|BGM Generation|Soundtrack)\s+"
        r"(?P<model>Mureka(?:\s+[A-Za-z0-9-]+)*)\s+"
        r"\$(?P<price>\d+(?:\.\d+)?)\s*/\s*song",
        flags=re.I,
    )
    for match in pattern.finditer(text):
        records.append(
            music_count_record(
                source,
                context,
                model_name=match.group("model"),
                bill_condition=match.group("condition"),
                price=float(match.group("price")),
            )
        )
    records.extend(_section_records(text, source, context))
    return _dedupe(_resolve_price_consensus(records))


def _section_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    sections = [
        ("Lyrics to song", "Prompt to song", "Lyrics to song", "song"),
        ("Prompt to song", "BGM (Back Ground Music) generation", "Prompt to song", "song"),
        ("BGM Generation", "Soundtrack", "BGM Generation", "BGM"),
    ]
    for start, end, condition, unit in sections:
        segment = _between(text, start, end)
        pattern = re.compile(
            rf"(?P<model>(?:V\d+(?:\.\d+)?|O\d+)(?:\s+(?:V\d+(?:\.\d+)?|O\d+))*)"
            rf"\s+\$\s*(?P<price>\d+(?:\.\d+)?)\s*/\s*{unit}",
            flags=re.I,
        )
        for match in pattern.finditer(segment):
            records.append(
                music_count_record(
                    source,
                    context,
                    model_name=match.group("model"),
                    bill_condition=condition,
                    price=float(match.group("price")),
                )
            )
    return records


def _parse_pricing_chunk_from_page(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    pricing_chunk = _fetch_pricing_chunk(html, source, context)
    if not pricing_chunk:
        return []
    return _parse_pricing_chunk(pricing_chunk, source, context)


def _fetch_pricing_chunk(
    html: str,
    source: ChannelSource,
    context: RunContext,
) -> str:
    script_urls = _same_origin_js_urls(html, source.website_url)
    for script_url in script_urls:
        if "/pricing-" in script_url:
            return _fetch_optional(script_url, context)
    for script_url in script_urls:
        script_text = _fetch_optional(script_url, context)
        if not script_text:
            continue
        match = re.search(r"(?:/)?static/js/pricing-[A-Za-z0-9_-]+\.js", script_text)
        if match is not None:
            pricing_url = urljoin(source.website_url, "/" + match.group(0).lstrip("/"))
            return _fetch_optional(pricing_url, context)
    return ""


def _same_origin_js_urls(html: str, base_url: str) -> list[str]:
    base_host = urlparse(base_url).netloc
    soup = BeautifulSoup(html, "html.parser")
    urls: list[str] = []
    for tag in soup.find_all(["script", "link"]):
        raw_url = tag.get("src") or tag.get("href")
        if not isinstance(raw_url, str) or not raw_url.endswith(".js"):
            continue
        resolved = urljoin(base_url, raw_url)
        if urlparse(resolved).netloc == base_host and resolved not in urls:
            urls.append(resolved)
    return urls


def _fetch_optional(url: str, context: RunContext) -> str:
    try:
        return fetch_text(url, context.timeout_seconds)
    except Exception:
        return ""


def _parse_pricing_chunk(
    js: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    variable_map = _price_list_variable_map(js)
    for table_type, variable_name in variable_map:
        expression = _assignment_expression(js, variable_name)
        table_records = _records_from_chunk_expression(
            expression,
            table_type,
            source,
            context,
        )
        if table_type == "lyrics_song" and not table_records:
            table_records = _lyrics_song_records(js, source, context)
        records.extend(table_records)
    for table_type, expression in _inline_price_lists(js):
        records.extend(
            _records_from_chunk_expression(expression, table_type, source, context)
        )
    return _dedupe(_resolve_price_consensus(records))


SERVICE_NAMES = {
    "lyrics_song": "Lyrics to song",
    "prompt_song": "Prompt to song",
    "bgm": "BGM Generation",
    "soundtrack": "Soundtrack",
    "lyric": "Lyric Generation",
    "single_track": "Single Track Generation",
    "vocal_cloning": "Vocal Cloning",
    "download": "Export Stem Audio",
    "model": "Custom Music Model",
    "extend": "Extend Song",
    "remix": "Remix",
    "partial_edit": "Region Editing",
    "describe_song": "Describe Song",
    "music_transcription": "Music Transcription",
    "lyric_video": "Lyrics Video",
    "tts": "Text to Speech",
}

AUDIO_PROCESSING_SERVICES = {
    "Recognize Song",
    "Describe Song",
    "Music Transcription",
    "Export Stem Audio",
}


def _price_list_variable_map(js: str) -> list[tuple[str, str]]:
    mappings: list[tuple[str, str]] = []
    for match in re.finditer(r'tableType:"(?P<table_type>[^"]+)"', js):
        tail = js[match.end() : match.end() + 180]
        price_list = re.search(
            r'priceList:(?:"Mureka"===w\.appname\?)?(?P<name>[A-Za-z_$][A-Za-z0-9_$]*)',
            tail,
        )
        if price_list is not None:
            mapping = (match.group("table_type"), price_list.group("name"))
            if mapping not in mappings:
                mappings.append(mapping)
    return mappings


def _inline_price_lists(js: str) -> list[tuple[str, str]]:
    lists: list[tuple[str, str]] = []
    for match in re.finditer(r'tableType:"(?P<table_type>[^"]+)"', js):
        marker_index = js.find("priceList:", match.end(), match.end() + 220)
        if marker_index < 0:
            continue
        value_index = marker_index + len("priceList:")
        while value_index < len(js) and js[value_index].isspace():
            value_index += 1
        if value_index >= len(js) or js[value_index] != "[":
            continue
        open_index = value_index
        close_index = _matching_index(js, open_index, "[", "]")
        if close_index > open_index:
            lists.append((match.group("table_type"), js[open_index : close_index + 1]))
    return lists


def _assignment_expression(js: str, variable_name: str) -> str:
    match = re.search(rf"(?<![A-Za-z0-9_$]){re.escape(variable_name)}=", js)
    if match is None:
        return ""
    start = match.end()
    end = _expression_end(js, start)
    return js[start:end]


def _expression_end(text: str, start: int) -> int:
    depths = {"(": 0, "[": 0, "{": 0}
    closing = {")": "(", "]": "[", "}": "{"}
    quote: str | None = None
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {'"', "'"}:
            quote = char
        elif char in depths:
            depths[char] += 1
        elif char in closing:
            depths[closing[char]] -= 1
        elif char in {",", ";"} and all(depth == 0 for depth in depths.values()):
            return index
    return len(text)


def _records_from_chunk_expression(
    expression: str,
    table_type: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    records: list[PriceRecord] = []
    for block in _object_blocks(expression):
        models = _string_list(block, "model")
        price_text = _string_field(block, "price")
        if not models or not price_text:
            continue
        service_name = _chunk_service_name(table_type, block)
        if table_type == "model" and any(_money_value(model) is not None for model in models):
            training_price = next(
                (_money_value(model) for model in models if _money_value(model) is not None),
                None,
            )
            if training_price is not None:
                records.append(
                    _call_count_record(
                        source,
                        context,
                        "Custom Music Model",
                        "音乐",
                        "按模型训练次数(次)",
                        "Custom Music Model Training Fee",
                        training_price,
                    )
                )
            models = ["Custom Music Model"]
        for model_name in models:
            record = _chunk_price_record(
                source,
                context,
                model_name,
                service_name,
                price_text,
                block,
            )
            if record is not None:
                records.append(record)
    return records


def _lyrics_song_records(
    js: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    expression = _assignment_expression(js, "ni")
    records: list[PriceRecord] = []
    for block in _object_blocks(expression):
        models = _string_list(block, "model")
        price_text = _string_field(block, "price")
        if "V7.6" not in models and "O2" not in models:
            models = ["O2", *models]
        for model_name in models:
            record = _chunk_price_record(
                source,
                context,
                model_name,
                SERVICE_NAMES["lyrics_song"],
                price_text,
                block,
            )
            if record is not None:
                records.append(record)
    return records


def _chunk_service_name(table_type: str, block: str) -> str:
    service = _string_field(block, "service").lower()
    if "recongnition" in service or "recognition" in service:
        return "Recognize Song"
    if service:
        return SERVICE_NAMES.get(table_type, table_type)
    if table_type == "tts":
        type_values = _string_list(block, "type")
        if type_values:
            detail = type_values[0].removeprefix("pricing.").replace("_", " ")
            return f"{SERVICE_NAMES['tts']}; {detail}"
    return SERVICE_NAMES.get(table_type, table_type)


def _chunk_price_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    bill_condition: str,
    price_text: str,
    block: str,
) -> PriceRecord | None:
    price = _unit_price(price_text)
    if price is None:
        return None
    normalized = price_text.lower()
    if "/line of lyrics" in normalized:
        return _call_count_record(
            source,
            context,
            model_name,
            "音乐",
            "按歌词生成数量(行)",
            bill_condition,
            price,
        )
    if "/lyric" in normalized:
        return _call_count_record(
            source,
            context,
            model_name,
            "音乐",
            "按歌词生成数量(首)",
            bill_condition,
            price,
        )
    if "/vocal" in normalized:
        return _call_count_record(
            source,
            context,
            model_name,
            "音频",
            "按音色生成数量(个)",
            bill_condition,
            price,
        )
    if "/video" in normalized:
        return video_count_record(source, context, model_name, price, bill_condition)
    if "/hour" in normalized:
        return PriceRecord(
            vendor_name=source.vendor_name,
            channel_name=source.channel_name,
            model_name=model_name,
            model_type="音频",
            bill_type="按音频生成时长(时)",
            bill_condition=bill_condition,
            traffic_type="standard",
            audio_duration_price=price,
            currency=source.default_currency,
            website_url=source.website_url,
            effective_date=context.update_time.strftime("%Y-%m-%d"),
            update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
            is_history=0,
        )
    if "/song" in normalized and bill_condition in AUDIO_PROCESSING_SERVICES:
        return _call_count_record(
            source,
            context,
            model_name,
            "音频",
            "按音频处理数量(首)",
            bill_condition,
            price,
        )
    if "/song" in normalized or "/bgm" in normalized:
        return music_count_record(source, context, model_name, price, bill_condition)
    return None


def _call_count_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    model_type: str,
    bill_type: str,
    bill_condition: str,
    price: float,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type=bill_type,
        bill_condition=bill_condition,
        traffic_type="standard",
        call_count_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _unit_price(value: str) -> float | None:
    match = re.search(r"\$\s*(\d+(?:\.\d+)?)\s*/", value)
    return float(match.group(1)) if match is not None else None


def _money_value(value: str) -> float | None:
    match = re.fullmatch(r"\$\s*(\d+(?:\.\d+)?)", value.strip())
    return float(match.group(1)) if match is not None else None


class _ChunkPriceItem:
    def __init__(
        self,
        models: list[str],
        price_text: str,
        amount: str,
        concurrent: int | None,
    ) -> None:
        self.models = models
        self.price_text = price_text
        self.amount = amount
        self.concurrent = concurrent


def _music_records_from_chunk_item(
    source: ChannelSource,
    context: RunContext,
    condition: str,
    models: list[str],
    item: _ChunkPriceItem,
    price_text: str | None = None,
) -> list[PriceRecord]:
    price = _song_or_bgm_price(price_text or item.price_text)
    if price is None or not models:
        return []
    bill_condition = condition
    if item.amount:
        bill_condition += f"; 充值金额={item.amount}"
    if item.concurrent is not None:
        bill_condition += f"; 并发={item.concurrent}"
    return [
        music_count_record(
            source,
            context,
            model_name=" ".join(models),
            bill_condition=bill_condition,
            price=price,
        )
    ]


def _price_array_items(js: str, name: str) -> list[_ChunkPriceItem]:
    array_source = _array_source(js, name)
    if not array_source:
        return []
    items: list[_ChunkPriceItem] = []
    for block in _object_blocks(array_source):
        models = _string_list(block, "model")
        price_text = _string_field(block, "price")
        if not models or not price_text:
            continue
        items.append(
            _ChunkPriceItem(
                models=models,
                price_text=price_text,
                amount=_string_field(block, "amount"),
                concurrent=_jobs_concurrent(block),
            )
        )
    return items


def _array_source(js: str, name: str) -> str:
    marker = f"{name}=["
    marker_index = js.find(marker)
    if marker_index < 0:
        return ""
    open_index = js.find("[", marker_index)
    close_index = _matching_index(js, open_index, "[", "]")
    if close_index < 0:
        return ""
    return js[open_index : close_index + 1]


def _object_blocks(array_source: str) -> list[str]:
    blocks: list[str] = []
    index = 0
    while index < len(array_source):
        if array_source[index] != "{":
            index += 1
            continue
        close_index = _matching_index(array_source, index, "{", "}")
        if close_index < 0:
            break
        blocks.append(array_source[index : close_index + 1])
        index = close_index + 1
    return blocks


def _matching_index(text: str, open_index: int, open_char: str, close_char: str) -> int:
    if open_index < 0:
        return -1
    depth = 0
    quote: str | None = None
    escaped = False
    for index in range(open_index, len(text)):
        char = text[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
        elif char == open_char:
            depth += 1
        elif char == close_char:
            depth -= 1
            if depth == 0:
                return index
    return -1


def _string_list(block: str, field_name: str) -> list[str]:
    match = re.search(rf"{field_name}:\[(?P<body>.*?)\]", block, flags=re.S)
    if match is None:
        return []
    return re.findall(r'"([^"]+)"', match.group("body"))


def _string_field(block: str, field_name: str) -> str:
    match = re.search(rf"{field_name}:\"(?P<value>[^\"]*)\"", block)
    return match.group("value") if match is not None else ""


def _jobs_concurrent(block: str) -> int | None:
    match = re.search(r"jobs:\{[^}]*concurrent:(?P<value>\d+)", block)
    return int(match.group("value")) if match is not None else None


def _song_or_bgm_price(value: str) -> float | None:
    match = re.search(r"\$\s*(?P<price>\d+(?:\.\d+)?)\s*/\s*(?:song|BGM)", value, flags=re.I)
    return float(match.group("price")) if match is not None else None


def _between(text: str, start_marker: str, end_marker: str) -> str:
    start = text.find(start_marker)
    if start < 0:
        return ""
    end = text.find(end_marker, start + len(start_marker))
    return text[start:end] if end >= 0 else text[start:]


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


def _resolve_price_consensus(records: list[PriceRecord]) -> list[PriceRecord]:
    grouped: dict[tuple[object, ...], list[PriceRecord]] = {}
    for record in records:
        identity = tuple(getattr(record, field_name) for field_name in PRICE_IDENTITY_FIELDS)
        grouped.setdefault(identity, []).append(record)

    resolved: list[PriceRecord] = []
    for identity, candidates in grouped.items():
        signatures = [
            tuple(getattr(record, field_name) for field_name in PRICE_VALUE_FIELDS)
            for record in candidates
        ]
        counts = Counter(signatures)
        highest_count = max(counts.values())
        winners = [signature for signature, count in counts.items() if count == highest_count]
        if len(winners) != 1:
            model_name = identity[2]
            bill_condition = identity[5]
            raise RuntimeError(
                "Mureka official pricing data contains equally supported conflicting prices "
                f"for model={model_name!r}, condition={bill_condition!r}"
            )
        winning_signature = winners[0]
        resolved.append(candidates[signatures.index(winning_signature)])
    return resolved


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
