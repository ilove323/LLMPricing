from __future__ import annotations

import re

from llm_pricing.models import ChannelSource, PriceRecord, RunContext


def clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def parse_price(value: str) -> float | None:
    if value.strip() in {"", "-", "\\-", "N/A", "Not supported", "Not supported yet"}:
        return None
    match = re.search(r"[-+]?\d+(?:\.\d+)?", value.replace(",", ""))
    return float(match.group(0)) if match else None


def infer_model_type(model_name: str, default: str = "多模态") -> str:
    if default not in {"多模态", "生文"}:
        return default
    normalized = model_name.lower()
    if any(marker in normalized for marker in ("embedding", "embed")) or "向量" in model_name:
        return "向量"
    if any(
        marker in normalized
        for marker in ("tts", "transcribe", "realtime-whisper", "realtime-translate")
    ):
        return "音频"
    if "safeguard" in normalized or "gpt-3.5" in normalized:
        return "生文"
    if (
        re.match(r"^o\d(?:\b|[- ])", normalized)
        or "gpt-oss" in normalized
        or "gpt oss" in normalized
        or any(marker in normalized for marker in ("codex", "coder", "code"))
    ):
        return "编码推理"
    return default


def token_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    bill_condition: str,
    traffic_type: str = "standard",
    model_type: str = "多模态",
    input_token_price: float | None = None,
    output_token_price: float | None = None,
    cache_read_price: float | None = None,
    cache_creation_price: float | None = None,
    cache_creation_5m_price: float | None = None,
    cache_creation_1h_price: float | None = None,
    input_audio_price: float | None = None,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type="按输入输出tokens(百万)",
        bill_condition=bill_condition,
        traffic_type=traffic_type,
        input_token_price=input_token_price,
        output_token_price=output_token_price,
        cache_read_price=cache_read_price,
        cache_creation_price=cache_creation_price,
        cache_creation_5m_price=cache_creation_5m_price,
        cache_creation_1h_price=cache_creation_1h_price,
        input_audio_price=input_audio_price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def image_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    price: float,
    bill_condition: str = "default",
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type="生图",
        bill_type="按图片生成数量(张)",
        bill_condition=bill_condition,
        traffic_type="standard",
        image_gen_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def video_count_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    price: float,
    bill_condition: str = "default",
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type="视频",
        bill_type="按视频生成条数(条)",
        bill_condition=bill_condition,
        traffic_type="standard",
        video_count_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def music_count_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    price: float,
    bill_condition: str = "default",
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type="音乐",
        bill_type="按音乐生成数量(首)",
        bill_condition=bill_condition,
        traffic_type="standard",
        music_count_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )


def subscription_month_record(
    source: ChannelSource,
    context: RunContext,
    model_name: str,
    price: float,
    model_type: str,
    bill_condition: str = "default",
) -> PriceRecord:
    return PriceRecord(
        vendor_name=source.vendor_name,
        channel_name=source.channel_name,
        model_name=model_name,
        model_type=model_type,
        bill_type="按订阅价格(月)",
        bill_condition=bill_condition,
        traffic_type="standard",
        subscription_month_price=price,
        currency=source.default_currency,
        website_url=source.website_url,
        effective_date=context.update_time.strftime("%Y-%m-%d"),
        update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )
