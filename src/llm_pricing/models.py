from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

PRICE_COLUMNS = [
    "vendor_name",
    "channel_name",
    "model_name",
    "model_type",
    "bill_type",
    "bill_condition",
    "traffic_type",
    "input_token_price",
    "output_token_price",
    "thought_token_price",
    "cache_read_price",
    "cache_creation_price",
    "cache_creation_5m_price",
    "cache_creation_1h_price",
    "input_audio_price",
    "video_count_price",
    "video_duration_price",
    "image_gen_price",
    "char_input_price",
    "audio_duration_price",
    "credits_unit_price",
    "currency",
    "website_url",
    "effective_date",
    "update_time",
    "is_history",
]

COMMON_PRICE_COLUMNS = [
    "vendor_name",
    "channel_name",
    "model_name",
    "model_type",
    "bill_type",
    "bill_condition",
    "traffic_type",
]

COMMON_TRAILING_COLUMNS = [
    "currency",
    "website_url",
    "effective_date",
    "update_time",
    "is_history",
]

PRICE_VALUE_FIELDS = [
    "input_token_price",
    "output_token_price",
    "thought_token_price",
    "cache_read_price",
    "cache_creation_price",
    "cache_creation_5m_price",
    "cache_creation_1h_price",
    "input_audio_price",
    "video_count_price",
    "video_duration_price",
    "image_gen_price",
    "char_input_price",
    "audio_duration_price",
    "credits_unit_price",
]

BILL_TYPE_ORDER = [
    "按输入输出tokens(百万)",
    "按视频生成时长(秒)",
    "按视频生成条数(条)",
    "按图片生成数量(张)",
    "按输入字符长度(万)",
    "按音频生成时长(分钟)",
    "按生成消耗积分(个)",
]

BILL_TYPES = set(BILL_TYPE_ORDER)

BILL_TYPE_PRICE_FIELDS = {
    "按输入输出tokens(百万)": [
        "input_token_price",
        "output_token_price",
        "thought_token_price",
        "cache_read_price",
        "cache_creation_price",
        "cache_creation_5m_price",
        "cache_creation_1h_price",
        "input_audio_price",
    ],
    "按视频生成时长(秒)": ["video_duration_price"],
    "按视频生成条数(条)": ["video_count_price"],
    "按图片生成数量(张)": ["image_gen_price"],
    "按输入字符长度(万)": ["char_input_price"],
    "按音频生成时长(分钟)": ["audio_duration_price"],
    "按生成消耗积分(个)": ["credits_unit_price"],
}

PRICE_IDENTITY_FIELDS = [
    "vendor_name",
    "channel_name",
    "model_name",
    "model_type",
    "bill_type",
    "bill_condition",
    "traffic_type",
    "currency",
]

TRAFFIC_TYPES = {"standard", "priority", "batch", "flex"}


class PriceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor_name: str
    channel_name: str
    model_name: str
    model_type: str
    bill_type: str
    bill_condition: str = "default"
    traffic_type: str = "standard"
    input_token_price: float | None = None
    output_token_price: float | None = None
    thought_token_price: float | None = None
    cache_read_price: float | None = None
    cache_creation_price: float | None = None
    cache_creation_5m_price: float | None = None
    cache_creation_1h_price: float | None = None
    input_audio_price: float | None = None
    video_count_price: float | None = None
    video_duration_price: float | None = None
    image_gen_price: float | None = None
    char_input_price: float | None = None
    audio_duration_price: float | None = None
    credits_unit_price: float | None = None
    currency: str
    website_url: str
    effective_date: str
    update_time: str
    is_history: int = 0

    def to_excel_row(self) -> dict[str, Any]:
        return {column: getattr(self, column) for column in PRICE_COLUMNS}


@dataclass(frozen=True)
class ChannelSource:
    vendor_name: str
    default_currency: str
    channel_name: str
    website_url: str
    collector: str
    enabled: bool = True


@dataclass(frozen=True)
class RunContext:
    update_time: datetime
    timeout_seconds: float = 30.0
    max_pages: int = 100
