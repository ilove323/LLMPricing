from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import Tag

from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext


class MiniMaxMiniMaxCollector:
    name = "minimax_minimax"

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
    records: list[PriceRecord] = []
    for cells in rows[1:]:
        if _is_token_table(header, cells):
            records.append(_token_record(header, cells, source, context))
        elif _is_character_table(header, cells):
            record = _character_record(header, cells, source, context)
            if record is not None:
                records.append(record)
        elif _is_model_price_table(header, cells):
            record = _model_price_record(cells, source, context)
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


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _is_token_table(header: list[str], cells: list[str]) -> bool:
    return len(cells) >= 3 and header[:3] == ["model", "input", "output"]


def _is_character_table(header: list[str], cells: list[str]) -> bool:
    return len(cells) >= 3 and header[:3] == ["api", "model", "price"]


def _is_model_price_table(header: list[str], cells: list[str]) -> bool:
    return len(cells) >= 2 and header[:2] == ["model", "price"]


def _token_record(
    header: list[str],
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord:
    cache_read_price: float | None = None
    cache_creation_price: float | None = None
    if "prompt caching read" in header:
        cache_read_price = _last_price(_cell(cells, header.index("prompt caching read")))
    if "prompt caching write" in header:
        cache_creation_price = _last_price(_cell(cells, header.index("prompt caching write")))
    return _record(
        source,
        context,
        model_name=_cell(cells, 0),
        model_type="多模态",
        bill_type="按输入输出tokens(百万)",
        bill_condition="default",
        input_token_price=_last_price(_cell(cells, 1)),
        output_token_price=_last_price(_cell(cells, 2)),
        cache_read_price=cache_read_price,
        cache_creation_price=cache_creation_price,
    )


def _character_record(
    header: list[str],
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord | None:
    price_text = _cell(cells, header.index("price"))
    if "character" not in price_text.lower():
        return None
    price = _last_price(price_text)
    if price is None:
        return None
    if re.search(r"/\s*m\s*characters?|per\s+m\s*characters?", price_text, flags=re.IGNORECASE):
        price = price / 100
    return _record(
        source,
        context,
        model_name=_cell(cells, header.index("model")),
        model_type="音频",
        bill_type="按输入字符长度(万)",
        bill_condition=_cell(cells, header.index("api")).lower() or "default",
        char_input_price=price,
    )


def _model_price_record(
    cells: list[str],
    source: ChannelSource,
    context: RunContext,
) -> PriceRecord | None:
    model_name = _cell(cells, 0)
    price_text = _cell(cells, 1)
    price = _first_price(price_text)
    if price is None:
        return None
    lower_model = model_name.lower()
    lower_price = price_text.lower()
    if "per image" in lower_price or lower_model.startswith("image"):
        return _record(
            source,
            context,
            model_name=model_name,
            model_type="图像",
            bill_type="按图片生成数量(张)",
            bill_condition="default",
            image_gen_price=price,
        )
    if "video" in lower_model or "video" in lower_price:
        return _record(
            source,
            context,
            model_name=model_name,
            model_type="视频",
            bill_type="按视频生成条数(条)",
            bill_condition="default",
            video_count_price=price,
        )
    return None


def _cell(cells: list[str], index: int) -> str:
    return cells[index] if index < len(cells) else ""


def _prices(value: str) -> list[float]:
    return [float(match) for match in re.findall(r"[-+]?\d+(?:\.\d+)?", value.replace(",", ""))]


def _first_price(value: str) -> float | None:
    prices = _prices(value)
    return prices[0] if prices else None


def _last_price(value: str) -> float | None:
    prices = _prices(value)
    return prices[-1] if prices else None


def _record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    model_type: str,
    bill_type: str,
    bill_condition: str,
    input_token_price: float | None = None,
    output_token_price: float | None = None,
    cache_read_price: float | None = None,
    cache_creation_price: float | None = None,
    video_count_price: float | None = None,
    image_gen_price: float | None = None,
    char_input_price: float | None = None,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type=bill_type,
        bill_condition=bill_condition,
        traffic_type="standard",
        input_token_price=input_token_price,
        output_token_price=output_token_price,
        cache_read_price=cache_read_price,
        cache_creation_price=cache_creation_price,
        video_count_price=video_count_price,
        image_gen_price=image_gen_price,
        char_input_price=char_input_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
