import json
from datetime import datetime

from llm_pricing.collectors.volcengine_volcengine import (
    VolcengineVolcengineCollector,
    _context_condition,
)
from llm_pricing.models import ChannelSource, RunContext


def test_volcengine_collector_parses_rendered_pricing_text(monkeypatch) -> None:
    html = """
<html><body>
定价（单位：元/千tokens）
字节跳动 Doubao-Seed-2.0-pro（32k输入） 输入长度[0,32] 推理（输入） 0.0032
字节跳动 Doubao-Seed-2.0-pro（32k输出） 输入长度[0,32] 推理（输出） 0.016
字节跳动 Doubao-Seed-2.0-pro（32k批量输入） 输入长度[0,32] 批量推理（输入） 0.0016
字节跳动 Doubao-Seed-2.0-pro（32k批量输出） 输入长度[0,32] 批量推理（输出） 0.008
字节跳动 Doubao-Seed-2.0-code（输入） 32k 推理（输入） 0.004
字节跳动 Doubao-embedding-large（输入） 32k 推理（输入） 0.0005
深度求索 DeepSeek-V3(批量输入) 128k 批量推理（输入） 0.001
深度求索 DeepSeek-V3(批量输出) 128k 批量推理（输出） 0.004
GUI Agent模型
字节跳动 Doubao-1.5-UI-TARS（输入） 32k 推理（输入） 0.0035
字节跳动 Doubao-1.5-UI-TARS（输出） 32k 推理（输出） 0.012
视觉大模型
模型提供方 模型名称 单价 单位（元/次） 免费额度
字节跳动 Doubao-Seedance-1.5-pro（有声视频） 0.02 千tokens 200万tokens
语音大模型
模型提供方 模型 服务类型 定价（单位：元/万字符） 免费额度
字节跳动 语音合成大模型 推理服务 5 5000 字符
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="volcengine",
        default_currency="CNY",
        channel_name="volcengine",
        website_url="https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd",
        collector="volcengine_volcengine",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = VolcengineVolcengineCollector().collect(source, context)

    standard = next(
        record
        for record in records
        if record.model_name == "Doubao-Seed-2.0-pro" and record.traffic_type == "standard"
    )
    batch = next(
        record
        for record in records
        if record.model_name == "Doubao-Seed-2.0-pro" and record.traffic_type == "batch"
    )
    gui = next(record for record in records if record.model_name == "Doubao-1.5-UI-TARS")
    code = next(record for record in records if record.model_name == "Doubao-Seed-2.0-code")
    embedding = next(
        record for record in records if record.model_name == "Doubao-embedding-large"
    )
    deepseek = next(record for record in records if record.model_name == "DeepSeek-V3")
    video = next(record for record in records if record.model_name.startswith("Doubao-Seedance"))
    char = next(record for record in records if record.model_name == "语音合成大模型")
    assert standard.bill_condition == "输入tokens>=0且<=32k"
    assert standard.input_token_price == 3.2
    assert standard.output_token_price == 16.0
    assert standard.currency == "CNY"
    assert batch.input_token_price == 1.6
    assert batch.output_token_price == 8.0
    assert gui.input_token_price == 3.5
    assert gui.output_token_price == 12.0
    assert code.model_type == "编码推理"
    assert embedding.model_type == "向量"
    assert deepseek.traffic_type == "batch"
    assert deepseek.input_token_price == 1.0
    assert deepseek.output_token_price == 4.0
    assert video.output_token_price == 20.0
    assert char.bill_type == "按输入字符长度(万)"
    assert char.model_type == "音频"
    assert char.char_input_price == 5.0


def test_volcengine_collector_does_not_fallback_to_renderer_when_http_has_no_prices(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine.fetch_text",
        lambda url, timeout_seconds: "<html>ark_bd</html>",
    )
    source = ChannelSource(
        vendor_name="volcengine",
        default_currency="CNY",
        channel_name="volcengine",
        website_url="https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd",
        collector="volcengine_volcengine",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = VolcengineVolcengineCollector().collect(source, context)

    assert records == []


def test_volcengine_collector_parses_loader_and_get_table_api(monkeypatch) -> None:
    template_code = "CLT-test"
    loader_payload = {
        "ssrTemplate": {
            "TemplateCode": template_code,
            "Template": json.dumps(
                {
                    "Fields": {
                        "Table4pkgft6g": {
                            "Type": "Table",
                            "Columns": [
                                {
                                    "Title": "模型",
                                    "Type": "chargeItem",
                                    "Data": [
                                        {
                                            "ConfigurationName": "Doubao-Seed-2.0-lite",
                                            "DisplayName": "Doubao-Seed-2.0-lite批量推理-输入",
                                            "ChargeItemCode": "lite_input_batch",
                                        },
                                        {
                                            "ConfigurationName": "Doubao-Seed-2.0-lite",
                                            "DisplayName": "Doubao-Seed-2.0-lite批量推理-输出",
                                            "ChargeItemCode": "lite_output_batch",
                                        },
                                    ],
                                },
                                {
                                    "Title": "上下文长度",
                                    "Type": "enum",
                                    "Data": ["0-32k", "0-32k"],
                                },
                                {
                                    "Title": "服务类型",
                                    "Type": "enum",
                                    "Data": ["批量推理（输入）", "批量推理（输出）"],
                                },
                                {
                                    "Title": "定价（单位：元/千tokens）",
                                    "Type": "price",
                                },
                            ],
                        },
                        "Tablee37ht888": {
                            "Type": "Table",
                            "Columns": [
                                {
                                    "Title": "模型名称",
                                    "Type": "chargeItem",
                                    "Data": [
                                        {
                                            "ConfigurationName": "Doubao-Seedream-5.0-Lite",
                                            "ChargeItemCode": "seedream_5_lite_i2i",
                                        }
                                    ],
                                },
                                {"Title": "定价（元/张）", "Type": "price"},
                            ],
                        },
                    }
                },
                ensure_ascii=False,
            ),
        }
    }

    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        if "__loader=__ssr_without_user/pricing/page" in url:
            return json.dumps(loader_payload, ensure_ascii=False)
        return "<html>ark_bd</html>"

    def fake_post_json(
        url: str,
        payload: dict[str, object],
        timeout_seconds: float,
    ) -> dict[str, object]:
        assert payload["TemplateCode"] == template_code
        return {
            "Result": {
                "TableList": [
                    {
                        "TableCode": "Table4pkgft6g",
                        "Rows": [
                            {
                                "ChargeItemCode": "lite_input_batch",
                                "PriceInfoList": [{"Price": "0.0003"}],
                            },
                            {
                                "ChargeItemCode": "lite_output_batch",
                                "PriceInfoList": [{"Price": "0.0018"}],
                            },
                        ],
                    },
                    {
                        "TableCode": "Tablee37ht888",
                        "Rows": [
                            {
                                "ChargeItemCode": "seedream_5_lite_i2i",
                                "PriceInfoList": [{"Price": "0.22"}],
                            }
                        ],
                    },
                ]
            }
        }

    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine.fetch_text",
        fake_fetch_text,
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine.post_json",
        fake_post_json,
    )
    source = ChannelSource(
        vendor_name="volcengine",
        default_currency="CNY",
        channel_name="volcengine",
        website_url="https://www.volcengine.com/pricing?tab=1&product=ark_bd",
        collector="volcengine_volcengine",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = VolcengineVolcengineCollector().collect(source, context)

    token = next(record for record in records if record.model_name == "Doubao-Seed-2.0-lite")
    image = next(record for record in records if record.model_name == "Doubao-Seedream-5.0-Lite")
    assert token.traffic_type == "batch"
    assert token.bill_condition == "输入tokens>=0且<=32k"
    assert token.input_token_price == 0.3
    assert token.output_token_price == 1.8
    assert image.bill_type == "按图片生成数量(张)"
    assert image.image_gen_price == 0.22


def test_volcengine_loader_uses_charge_item_metadata_when_enum_rows_are_misaligned(
    monkeypatch,
) -> None:
    template_code = "CLT-misaligned"
    model = "Doubao-Seed-2.0-mini"
    items = [
        {
            "ConfigurationName": model,
            "DisplayName": f"{model}_32k在线推理-单次输入（不含音频）",
            "ChargeItemCode": "seed_2_0_mini_32k_infer_input",
        },
        {
            "ConfigurationName": model,
            "DisplayName": f"{model}_32k在线推理-单次输入（含音频）",
            "ChargeItemCode": "seed_2_0_mini_32k_audio_input",
        },
        {
            "ConfigurationName": model,
            "DisplayName": f"{model}_32k在线推理-输出",
            "ChargeItemCode": "seed_2_0_mini_32k_infer_output",
        },
        {
            "ConfigurationName": model,
            "DisplayName": f"{model}_32k在线推理-缓存命中（不含音频）",
            "ChargeItemCode": "seed_2_0_mini_32k_kvcache_hit",
        },
        {
            "ConfigurationName": model,
            "DisplayName": f"{model}_32k在线推理-缓存命中（含音频）",
            "ChargeItemCode": "seed_2_0_mini_32k_kvcache_audio_hit",
        },
        {
            "ConfigurationName": model,
            "DisplayName": f"{model}缓存存储",
            "ChargeItemCode": "seed_2_0_mini_kvcache_storage",
        },
    ]
    loader_payload = {
        "ssrTemplate": {
            "TemplateCode": template_code,
            "Template": json.dumps(
                {
                    "Fields": {
                        "Table4pkgft6g": {
                            "Type": "Table",
                            "Columns": [
                                {"Title": "模型", "Type": "chargeItem", "Data": items},
                                {
                                    "Title": "上下文长度",
                                    "Type": "enum",
                                    # The live Volcengine template omits repeated enum cells.
                                    "Data": ["0-32k", "32-128k"],
                                },
                                {
                                    "Title": "服务类型",
                                    "Type": "enum",
                                    "Data": ["批量推理"],
                                },
                                {
                                    "Title": "定价（单位：元/千tokens）",
                                    "Type": "price",
                                },
                            ],
                        }
                    }
                },
                ensure_ascii=False,
            ),
        }
    }
    prices = {
        "seed_2_0_mini_32k_infer_input": "0.0002",
        "seed_2_0_mini_32k_audio_input": "0.003",
        "seed_2_0_mini_32k_infer_output": "0.002",
        "seed_2_0_mini_32k_kvcache_hit": "0.00004",
        "seed_2_0_mini_32k_kvcache_audio_hit": "0.0006",
        "seed_2_0_mini_kvcache_storage": "0.000017",
    }

    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine.fetch_text",
        lambda url, timeout_seconds: (
            json.dumps(loader_payload, ensure_ascii=False)
            if "__loader=__ssr_without_user/pricing/page" in url
            else "<html>ark_bd</html>"
        ),
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine.post_json",
        lambda url, payload, timeout_seconds: {
            "Result": {
                "TableList": [
                    {
                        "TableCode": "Table4pkgft6g",
                        "Rows": [
                            {
                                "ChargeItemCode": code,
                                "PriceInfoList": [{"Price": price}],
                            }
                            for code, price in prices.items()
                        ],
                    }
                ]
            }
        },
    )
    source = ChannelSource(
        vendor_name="volcengine",
        default_currency="CNY",
        channel_name="volcengine",
        website_url="https://www.volcengine.com/pricing?tab=1&product=ark_bd",
        collector="volcengine_volcengine",
    )
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = VolcengineVolcengineCollector().collect(source, context)
    model_records = [record for record in records if record.model_name == model]

    base = next(
        record
        for record in model_records
        if record.bill_condition == "输入tokens>=0且<=32k"
        and record.traffic_type == "standard"
    )
    non_audio_cache = next(
        record
        for record in model_records
        if record.bill_condition
        == "输入tokens>=0且<=32k; 缓存类型: 不含音频"
    )
    audio_cache = next(
        record
        for record in model_records
        if record.bill_condition == "输入tokens>=0且<=32k; 缓存类型: 含音频"
    )
    storage = next(
        record for record in model_records if record.bill_condition == "缓存存储"
    )
    assert {record.traffic_type for record in model_records} == {"standard"}
    assert base.input_token_price == 0.2
    assert base.input_audio_price == 3.0
    assert base.output_token_price == 2.0
    assert base.cache_read_price is None
    assert non_audio_cache.cache_read_price == 0.04
    assert audio_cache.cache_read_price == 0.6
    assert storage.cache_creation_price == 0.017


def test_volcengine_context_condition_uses_human_expression() -> None:
    assert _context_condition("0-32k") == "输入tokens>=0且<=32k"
    assert _context_condition("128-256k") == "输入tokens>128k且<=256k"
    assert _context_condition("-") == "default"
