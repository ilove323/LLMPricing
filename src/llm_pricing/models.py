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
    "music_count_price",
    "subscription_month_price",
    "call_count_price",
    "image_megapixel_price",
    "music_duration_price",
]

FIELD_DESCRIPTIONS = {
    "vendor_name": "模型厂商名称",
    "channel_name": "渠道名称",
    "model_name": "模型完整名称（含版本号）",
    "model_type": "模型类型",
    "bill_type": (
        "计费方式，枚举值：\n"
        "按输入输出tokens(百万)\n"
        "按视频生成时长(秒)\n"
        "按视频生成条数(条)\n"
        "按图片生成数量(张)\n"
        "按图片像素数量(百万像素)\n"
        "按输入字符长度(万)\n"
        "按音频生成时长(分钟)\n"
        "按音频生成时长(时)\n"
        "按音乐生成数量(首)\n"
        "按音乐生成时长(30秒)\n"
        "按歌词生成数量(首)\n"
        "按歌词生成数量(行)\n"
        "按音色生成数量(个)\n"
        "按模型训练次数(次)\n"
        "按音频处理数量(首)\n"
        "按订阅价格(月)\n"
        "按调用次数(次)\n"
        "按生成消耗积分(个)"
    ),
    "bill_condition": "阶梯计费条件表达式：如：输入tokens<=20万、输出tokens>20万等",
    "traffic_type": "流量类型：standard=标准，priority=优先级，batch=批量，flex=灵活/弹性",
    "input_token_price": "输入token单价 /百万tokens",
    "output_token_price": "输出token单价 /百万tokens",
    "thought_token_price": "思考token单价 /百万tokens",
    "cache_read_price": "缓存读取单价 /百万tokens",
    "cache_creation_price": "缓存创建单价 /百万tokens（默认TTL）",
    "cache_creation_5m_price": "5min缓存创建单价 /百万tokens",
    "cache_creation_1h_price": "1h缓存创建单价 /百万tokens",
    "input_audio_price": "音频输入单价 /百万tokens",
    "video_count_price": "视频生成单价 /条",
    "video_duration_price": "视频生成单价 /秒",
    "image_gen_price": "图片生成单价 /张",
    "char_input_price": "字符输入单价 /万字符",
    "audio_duration_price": "音频生成单价（单位由bill_type指定：分钟或小时）",
    "credits_unit_price": "积分消耗单价 /个",
    "currency": "货币单位\nUSD-美元;\nCNY-人民币",
    "website_url": "官网定价页地址",
    "effective_date": "该价格生效日期\nyyyy-MM-dd格式",
    "update_time": "数据更新时间\nyyyy-MM-dd HH:mm:ss格式",
    "is_history": "是否历史：0-当前，1-历史\n调价时旧行改1，新行填0",
    "music_count_price": "音乐生成单价 /首（扩展字段）",
    "subscription_month_price": "订阅价格 /月（扩展字段）",
    "call_count_price": "调用单价 /次（扩展字段）",
    "image_megapixel_price": "图片像素单价 /megapixel（扩展字段）",
    "music_duration_price": "音乐生成单价 /30秒（扩展字段，不换算官网单位）",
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
    "call_count_price",
    "image_megapixel_price",
    "music_duration_price",
    "credits_unit_price",
]

BILL_TYPE_ORDER = [
    "按输入输出tokens(百万)",
    "按视频生成时长(秒)",
    "按视频生成条数(条)",
    "按图片生成数量(张)",
    "按图片像素数量(百万像素)",
    "按输入字符长度(万)",
    "按音频生成时长(分钟)",
    "按音频生成时长(时)",
    "按音乐生成数量(首)",
    "按音乐生成时长(30秒)",
    "按歌词生成数量(首)",
    "按歌词生成数量(行)",
    "按音色生成数量(个)",
    "按模型训练次数(次)",
    "按音频处理数量(首)",
    "按订阅价格(月)",
    "按调用次数(次)",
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
    "按图片像素数量(百万像素)": ["image_megapixel_price"],
    "按输入字符长度(万)": ["char_input_price"],
    "按音频生成时长(分钟)": ["audio_duration_price"],
    "按音频生成时长(时)": ["audio_duration_price"],
    "按音乐生成数量(首)": ["music_count_price"],
    "按音乐生成时长(30秒)": ["music_duration_price"],
    "按歌词生成数量(首)": ["call_count_price"],
    "按歌词生成数量(行)": ["call_count_price"],
    "按音色生成数量(个)": ["call_count_price"],
    "按模型训练次数(次)": ["call_count_price"],
    "按音频处理数量(首)": ["call_count_price"],
    "按订阅价格(月)": ["subscription_month_price"],
    "按调用次数(次)": ["call_count_price"],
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

CURRENCIES = {"USD", "CNY"}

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
    "向量",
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
    call_count_price: float | None = None
    image_megapixel_price: float | None = None
    music_duration_price: float | None = None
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
    price_urls: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunContext:
    update_time: datetime
    timeout_seconds: float = 30.0
    max_pages: int = 100
