import json
from datetime import datetime

from llm_pricing.collectors.kling_kling import KlingKlingCollector, _specific_model_name
from llm_pricing.models import ChannelSource, RunContext


def test_kling_collector_parses_cny_api_prices_from_embedded_json(monkeypatch) -> None:
    pricing = {
        "zh": {
            "newImageApi": {
                "main": {
                    "list": [
                        {
                            "table": {
                                "data": [
                                    {
                                        "function": ["文生图", "图生图"],
                                        "model": "Kling Image 2.1",
                                        "price": ["4积分(¥0.1)/张", "8积分(¥0.2)/张"],
                                        "quality": ["1K、2K", "1K、2K"],
                                    }
                                ]
                            }
                        }
                    ]
                }
            },
            "newVideoApi": {
                "main": {
                    "list": [
                        {
                            "table": {
                                "data": [
                                    {
                                        "function": ["无声", "有声"],
                                        "model": "Kling 3.0",
                                        "p720": ["0.6积分(¥0.6)/秒", "0.9积分(¥0.9)/秒"],
                                        "p1080": ["0.8积分(¥0.8)/秒", "1.2积分(¥1.2)/秒"],
                                        "p4k": ["3.0积分(¥3.0)/秒", "3.0积分(¥3.0)/秒"],
                                        "spec": "按秒收费",
                                    }
                                ]
                            }
                        }
                    ]
                }
            },
        }
    }
    html = (
        "<html><body><script>window[\"kConf_ytech.klingWeb.devModelPageInfo_18n\"]="
        + json.dumps(pricing, ensure_ascii=False)
        + ";</script></body></html>"
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.kling_kling.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Kling",
        default_currency="CNY",
        channel_name="kling",
        website_url="https://kling.ai/dev/pricing",
        collector="kling_kling",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = KlingKlingCollector().collect(source, context)

    image = next(
        record
        for record in records
        if record.model_name == "Kling Image 2.1" and record.bill_condition.startswith("1K、2K")
    )
    video = next(
        record
        for record in records
        if record.model_name == "Kling 3.0" and record.bill_condition == "720p; 无声"
    )
    assert image.model_type == "生图"
    assert image.image_gen_price == 0.1
    assert image.currency == "CNY"
    assert video.model_type == "视频"
    assert video.bill_type == "按视频生成时长(秒)"
    assert video.video_duration_price == 0.6
    assert video.bill_condition == "720p; 无声"


def test_kling_collector_disambiguates_duplicate_video_conditions(monkeypatch) -> None:
    pricing = {
        "zh": {
            "newVideoApi": {
                "main": {
                    "list": [
                        {
                            "table": {
                                "data": [
                                    {
                                        "function": ["无声", "有声"],
                                        "model": "Kling 3.0",
                                        "p720": ["0.6积分(¥0.6)/秒", "0.9积分(¥0.9)/秒"],
                                        "p1080": [],
                                        "p4k": [],
                                        "spec": "按秒收费",
                                    }
                                ]
                            }
                        }
                    ]
                }
            }
        }
    }
    html = (
        "<html><body><script>window[\"kConf_ytech.klingWeb.devModelPageInfo_18n\"]="
        + json.dumps(pricing, ensure_ascii=False)
        + ";</script></body></html>"
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.kling_kling.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Kling",
        default_currency="CNY",
        channel_name="kling",
        website_url="https://kling.ai/dev/pricing",
        collector="kling_kling",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = KlingKlingCollector().collect(source, context)

    assert [record.bill_condition for record in records] == [
        "720p; 无声",
        "720p; 有声",
    ]
    assert {record.model_name for record in records} == {"Kling 3.0"}
    assert all("价格档位" not in record.bill_condition for record in records)


def test_kling_collector_expands_function_models_and_preserves_service_semantics(
    monkeypatch,
) -> None:
    pricing = {
        "zh": {
            "imageApi": {
                "list": [
                    {
                        "title": "图像生成 API",
                        "table": {
                            "data": [
                                {
                                    "model": "功能模型",
                                    "capabilities": ["图像编辑-扩图", "智能补全主体图"],
                                    "prices": ["8积分(¥0.2)", "20积分(¥0.5)"],
                                    "specs": ["-", "-"],
                                }
                            ]
                        },
                    }
                ]
            },
            "videoApi": {
                "list": [
                    {
                        "title": "功能模型",
                        "table": {
                            "data": [
                                {
                                    "capabilities": ["数字人", "文生音效", "人脸识别"],
                                    "prices": [
                                        "0.4积分(¥0.4)",
                                        "0.25积分(¥0.25)",
                                        "0.05积分(¥0.05)",
                                    ],
                                    "specs": [
                                        "标准（std）x 1s 时长",
                                        "3~10s 时长",
                                        "按调用次数计费",
                                    ],
                                }
                            ]
                        },
                    }
                ]
            },
        }
    }
    html = (
        "<html><body><script>window[\"kConf_ytech.klingWeb.devModelPageInfo_18n\"]="
        + json.dumps(pricing, ensure_ascii=False)
        + ";</script></body></html>"
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.kling_kling.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Kling",
        default_currency="CNY",
        channel_name="kling",
        website_url="https://kling.ai/dev/pricing",
        collector="kling_kling",
    )
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = KlingKlingCollector().collect(source, context)
    by_model = {record.model_name: record for record in records}

    assert by_model["Kling 功能模型-图像编辑-扩图"].image_gen_price == 0.2
    assert by_model["Kling 功能模型-智能补全主体图"].image_gen_price == 0.5
    digital_human = by_model["Kling 功能模型-数字人"]
    assert digital_human.model_type == "视频"
    assert digital_human.video_duration_price == 0.4
    sound_effect = by_model["Kling 功能模型-文生音效"]
    assert sound_effect.model_type == "音频"
    assert sound_effect.bill_type == "按调用次数(次)"
    assert sound_effect.call_count_price == 0.25
    face = by_model["Kling 功能模型-人脸识别"]
    assert face.model_type == "多模态"
    assert face.bill_type == "按调用次数(次)"
    assert face.call_count_price == 0.05


def test_kling_generic_capabilities_have_complete_brand_model_names() -> None:
    assert _specific_model_name("扩图", "") == "Kling 功能模型-扩图"
    assert _specific_model_name("动作控制", "") == "Kling 功能模型-动作控制"
    assert _specific_model_name("数字人", "") == "Kling 功能模型-数字人"
    assert _specific_model_name("Kling 3.0", "动作控制") == "Kling 3.0"
