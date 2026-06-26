from datetime import datetime

from llm_pricing.collectors.minimax_minimax import MiniMaxMiniMaxCollector
from llm_pricing.models import ChannelSource, RunContext


def test_minimax_collector_parses_token_char_video_and_image_prices(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr><th>Model</th><th>Input</th><th>Output</th><th>Prompt caching Read</th></tr>
    <tr>
      <td>MiniMax-M1</td><td>¥0.60 ¥0.30 / M tokens</td>
      <td>¥2.40 ¥1.20 / M tokens</td><td>¥0.30 / M tokens</td>
    </tr>
  </table>
  <table>
    <tr><th>API</th><th>Model</th><th>Price</th></tr>
    <tr><td>T2A</td><td>speech-02-hd</td><td>¥100/M characters</td></tr>
  </table>
  <table>
    <tr><th>Model</th><th>Price</th></tr>
    <tr><td>video-01</td><td>¥0.19 per 768P, 6s video</td></tr>
  </table>
  <table>
    <tr><th>Model</th><th>Price</th></tr>
    <tr><td>image-01</td><td>¥0.0035 per image</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.minimax_minimax.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="MiniMax",
        default_currency="CNY",
        channel_name="minimax",
        website_url="https://platform.minimaxi.com/docs/guides/pricing-paygo",
        collector="minimax_minimax",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = MiniMaxMiniMaxCollector().collect(source, context)

    token_record = next(
        record for record in records if record.bill_type == "按输入输出tokens(百万)"
    )
    char_record = next(record for record in records if record.bill_type == "按输入字符长度(万)")
    video_record = next(record for record in records if record.bill_type == "按视频生成条数(条)")
    image_record = next(record for record in records if record.bill_type == "按图片生成数量(张)")
    assert token_record.model_name == "MiniMax-M1"
    assert token_record.input_token_price == 0.3
    assert token_record.output_token_price == 1.2
    assert token_record.cache_read_price == 0.3
    assert char_record.model_name == "speech-02-hd"
    assert char_record.char_input_price == 1.0
    assert video_record.model_name == "video-01"
    assert video_record.video_count_price == 0.19
    assert image_record.model_name == "image-01"
    assert image_record.image_gen_price == 0.0035


def test_minimax_collector_parses_chinese_paygo_pricing_text(monkeypatch) -> None:
    html = """
<html><body>
语言模型 标准
模型 输入价格 元/百万 tokens 输出价格 元/百万 tokens 缓存读取 元/百万 tokens
MiniMax-M3 ≤ 512k 输入 tokens 永久五折 4.20 2.10 16.80 8.40 0.84 0.42
MiniMax-M3 > 512k 输入 tokens* 永久五折 8.40 4.20 33.60 16.80 1.68 0.84
模型 输入价格 元/百万 tokens 输出价格 元/百万 tokens 缓存读取 元/百万 tokens
MiniMax-M3 ≤ 512k 输入 tokens 永久五折 6.30 3.15 25.20 12.60 1.26 0.63
MiniMax-M3 > 512k 输入 tokens 永久五折 12.60 6.30 50.40 25.20 2.52 1.26
* 优先服务可让请求获得优先准入，从而更快响应并降低失败率。
调用时将 service_tier 设为 priority 即可启用。该层级按标准价格的 1.5 倍计费。
模型 输入价格 元/百万 tokens 输出价格 元/百万 tokens 缓存读取 元/百万 tokens 缓存写入 元/百万 tokens
MiniMax-M2.7 2.1 8.4 0.42 2.625
语音
API 模型 价格
T2A speech-2.8-hd 100元/百万字符
视频
模型 价格
MiniMax-Hailuo-02 生成视频 1.4 元/条
音乐
模型 价格
Music Generation 0.8 元/首
图像
模型 价格
image-01 0.03 元/张
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.minimax_minimax.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="MiniMax",
        default_currency="CNY",
        channel_name="minimax",
        website_url="https://platform.minimaxi.com/docs/guides/pricing-paygo",
        collector="minimax_minimax",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = MiniMaxMiniMaxCollector().collect(source, context)

    standard_short = next(
        record
        for record in records
        if record.model_name == "MiniMax-M3"
        and record.traffic_type == "standard"
        and record.bill_condition == "输入tokens<=512k"
    )
    priority_short = next(
        record
        for record in records
        if record.model_name == "MiniMax-M3"
        and record.traffic_type == "priority"
        and record.bill_condition == "输入tokens<=512k"
    )
    m27 = next(record for record in records if record.model_name == "MiniMax-M2.7")
    char = next(record for record in records if record.bill_type == "按输入字符长度(万)")
    video = next(record for record in records if record.bill_type == "按视频生成条数(条)")
    music = next(record for record in records if record.bill_type == "按音乐生成数量(首)")
    image = next(record for record in records if record.bill_type == "按图片生成数量(张)")
    assert standard_short.currency == "CNY"
    assert standard_short.model_type == "生文"
    assert standard_short.input_token_price == 2.1
    assert standard_short.output_token_price == 8.4
    assert standard_short.cache_read_price == 0.42
    assert priority_short.input_token_price == 3.15
    assert priority_short.output_token_price == 12.6
    assert m27.cache_creation_price == 2.625
    assert char.char_input_price == 1.0
    assert video.video_count_price == 1.4
    assert music.music_count_price == 0.8
    assert image.image_gen_price == 0.03
