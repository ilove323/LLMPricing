import subprocess
from datetime import datetime

from llm_pricing.collectors.volcengine_volcengine import VolcengineVolcengineCollector
from llm_pricing.models import ChannelSource, RunContext


def test_volcengine_collector_parses_rendered_pricing_text(monkeypatch) -> None:
    html = """
<html><body>
定价（单位：元/千tokens）
字节跳动 Doubao-Seed-2.0-pro（32k输入） 输入长度[0,32] 推理（输入） 0.0032
字节跳动 Doubao-Seed-2.0-pro（32k输出） 输入长度[0,32] 推理（输出） 0.016
字节跳动 Doubao-Seed-2.0-pro（32k批量输入） 输入长度[0,32] 批量推理（输入） 0.0016
字节跳动 Doubao-Seed-2.0-pro（32k批量输出） 输入长度[0,32] 批量推理（输出） 0.008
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
        vendor_name="Volcengine",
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
    assert deepseek.traffic_type == "batch"
    assert deepseek.input_token_price == 1.0
    assert deepseek.output_token_price == 4.0
    assert video.output_token_price == 20.0
    assert char.bill_type == "按输入字符长度(万)"
    assert char.char_input_price == 5.0


def test_volcengine_collector_parses_chrome_stdout_when_render_timeout(monkeypatch) -> None:
    rendered_html = """
<html><body>
字节跳动 Doubao-Seed-2.0-pro（32k输入） 输入长度[0,32] 推理（输入） 0.0032
字节跳动 Doubao-Seed-2.0-pro（32k输出） 输入长度[0,32] 推理（输出） 0.016
</body></html>
"""

    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(
            cmd=args[0],
            timeout=kwargs["timeout"],
            output=rendered_html.encode(),
            stderr=b"",
        )

    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine.fetch_text",
        lambda url, timeout_seconds: "<html>ark_bd</html>",
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.volcengine_volcengine._chrome_path",
        lambda: "chrome",
    )
    monkeypatch.setattr("llm_pricing.collectors.volcengine_volcengine.subprocess.run", fake_run)
    source = ChannelSource(
        vendor_name="Volcengine",
        default_currency="CNY",
        channel_name="volcengine",
        website_url="https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd",
        collector="volcengine_volcengine",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = VolcengineVolcengineCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].model_name == "Doubao-Seed-2.0-pro"
    assert records[0].input_token_price == 3.2
    assert records[0].output_token_price == 16.0
