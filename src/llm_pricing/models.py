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
    "music_count_price",
    "subscription_month_price",
    "credits_unit_price",
    "currency",
    "website_url",
    "effective_date",
    "update_time",
    "is_history",
]

FIELD_DESCRIPTIONS = {
    "vendor_name": "品牌名称",
    "channel_name": "渠道名称",
    "model_name": "模型名称",
    "model_type": "模型类型",
    "bill_type": "计费方式",
    "bill_condition": "计费条件",
    "traffic_type": "流量类型",
    "input_token_price": "输入 Token 单价（每百万 tokens）",
    "output_token_price": "输出 Token 单价（每百万 tokens）",
    "thought_token_price": "思考 Token 单价（每百万 tokens）",
    "cache_read_price": "缓存读取单价（每百万 tokens）",
    "cache_creation_price": "缓存写入/创建单价（每百万 tokens）",
    "cache_creation_5m_price": "5 分钟缓存写入单价（每百万 tokens）",
    "cache_creation_1h_price": "1 小时缓存写入单价（每百万 tokens）",
    "input_audio_price": "音频输入单价（每百万 tokens）",
    "video_count_price": "视频生成单价（每条）",
    "video_duration_price": "视频生成单价（每秒）",
    "image_gen_price": "图片生成单价（每张）",
    "char_input_price": "输入字符单价（每万字符）",
    "audio_duration_price": "音频生成单价（每分钟）",
    "music_count_price": "音乐生成单价（每首）",
    "subscription_month_price": "订阅价格（每月）",
    "credits_unit_price": "积分单价（每个）",
    "currency": "币种",
    "website_url": "官方价格页面",
    "effective_date": "价格生效日期",
    "update_time": "采集更新时间",
    "is_history": "是否历史价格（0 否，1 是）",
}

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
    "music_count_price",
    "subscription_month_price",
    "credits_unit_price",
]

BILL_TYPE_ORDER = [
    "按输入输出tokens(百万)",
    "按视频生成时长(秒)",
    "按视频生成条数(条)",
    "按图片生成数量(张)",
    "按输入字符长度(万)",
    "按音频生成时长(分钟)",
    "按音乐生成数量(首)",
    "按订阅价格(月)",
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
    "按音乐生成数量(首)": ["music_count_price"],
    "按订阅价格(月)": ["subscription_month_price"],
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

MODEL_TYPES = {
    "生文",
    "生图",
    "视频",
    "音频",
    "多模态",
    "编码推理",
    "音乐",
    "积分",
    "微调",
}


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
    music_count_price: float | None = None
    subscription_month_price: float | None = None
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
