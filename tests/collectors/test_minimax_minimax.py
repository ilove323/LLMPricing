import json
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
优先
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
MCP
模型 接口说明 输入价格 元/次
API-vlm 通过 Token Plan MCP 插件或工具自带的视觉接口调用 0.4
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
    api_call = next(record for record in records if record.bill_type == "按调用次数(次)")
    assert standard_short.currency == "CNY"
    assert standard_short.model_type == "编码推理"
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
    assert api_call.model_name == "API-vlm"
    assert api_call.model_type == "多模态"
    assert api_call.call_count_price == 0.4


def test_minimax_m3_traffic_type_comes_from_tab_label_not_row_position(monkeypatch) -> None:
    html = """
<html><body>
  <div role="tabpanel" aria-labelledby="标准">
    <table>
      <tr>
        <th>模型</th><th>输入价格 元/百万 tokens</th>
        <th>输出价格 元/百万 tokens</th><th>缓存读取 元/百万 tokens</th>
      </tr>
      <tr>
        <td>MiniMax-M3 ≤ 512k 输入 tokens 永久五折</td>
        <td>4.20 2.10</td><td>16.80 8.40</td><td>0.84 0.42</td>
      </tr>
    </table>
  </div>
  <div role="tabpanel" aria-labelledby="优先">
    <table>
      <tr>
        <th>模型</th><th>输入价格 元/百万 tokens</th>
        <th>输出价格 元/百万 tokens</th><th>缓存读取 元/百万 tokens</th>
      </tr>
      <tr>
        <td>MiniMax-M3 ≤ 512k 输入 tokens 永久五折</td>
        <td>6.30 3.15</td><td>25.20 12.60</td><td>1.26 0.63</td>
      </tr>
    </table>
  </div>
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
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = MiniMaxMiniMaxCollector().collect(source, context)

    by_traffic = {record.traffic_type: record for record in records}
    assert set(by_traffic) == {"standard", "priority"}
    assert by_traffic["standard"].input_token_price == 2.1
    assert by_traffic["priority"].input_token_price == 3.15
    assert all(record.model_type == "编码推理" for record in records)


def test_minimax_collector_parses_all_current_chinese_paygo_tables(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr>
      <th>模型</th><th>输入价格 元/百万 tokens</th>
      <th>输出价格 元/百万 tokens</th><th>缓存读取 元/百万 tokens</th>
      <th>缓存写入 元/百万 tokens</th>
    </tr>
    <tr><td>MiniMax-M2.7</td><td>2.1</td><td>8.4</td><td>0.42</td><td>2.625</td></tr>
  </table>
  <table>
    <tr><th>计费项</th><th>模型</th><th>接口说明</th><th>单价 元/万字符</th></tr>
    <tr><td>同步语音合成 T2A</td><td>speech-2.8-hd</td><td>短文本</td><td>3.5</td></tr>
  </table>
  <table>
    <tr><th>计费项</th><th>模型</th><th>接口说明</th><th>单价 元/音色</th></tr>
    <tr><td>音色设计 Voice Design</td><td>所有模型</td><td>生成音色</td><td>9.9 试听另收费</td></tr>
    <tr><td>快速复刻 Voice Cloning</td><td>所有模型</td><td>复刻音色</td><td>9.9</td></tr>
  </table>
  <table>
    <tr><th>模型</th><th>接口说明</th><th>单价 元/首</th></tr>
    <tr><td>Music-2.0</td><td>音乐生成</td><td>0.25</td></tr>
    <tr><td>歌词生成</td><td>歌词生成/编辑</td><td>0.05(限免)</td></tr>
  </table>
  <table>
    <tr><th>模型</th><th>接口说明</th><th>单价 元/张</th></tr>
    <tr><td>image-01 image-01-live</td><td>图像生成</td><td>0.025</td></tr>
  </table>
  <table>
    <tr><th>模型</th><th>接口说明</th><th>输入价格 元/次</th></tr>
    <tr><td>API-vlm</td><td>视觉接口调用</td><td>0.4</td></tr>
  </table>
  <table>
    <tr><th>服务端工具</th><th>接口说明</th><th>单价 元/次</th></tr>
    <tr><td>web_search</td><td>联网搜索</td><td>0.03</td></tr>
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
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = MiniMaxMiniMaxCollector().collect(source, context)

    m27 = [record for record in records if record.model_name == "MiniMax-M2.7"]
    assert len(m27) == 1
    assert m27[0].model_type == "编码推理"
    by_model = {record.model_name: record for record in records}
    assert by_model["speech-2.8-hd"].char_input_price == 3.5
    assert by_model["Voice Design"].bill_type == "按音色生成数量(个)"
    assert by_model["Voice Design"].call_count_price == 9.9
    assert by_model["Voice Cloning"].call_count_price == 9.9
    assert by_model["Music-2.0"].music_count_price == 0.25
    assert by_model["歌词生成"].bill_type == "按歌词生成数量(首)"
    assert by_model["歌词生成"].call_count_price == 0.05
    assert by_model["image-01"].image_gen_price == 0.025
    assert by_model["image-01-live"].image_gen_price == 0.025
    assert by_model["API-vlm"].call_count_price == 0.4
    assert by_model["web_search"].call_count_price == 0.03


def test_minimax_splits_multiple_official_model_names_into_rows(monkeypatch) -> None:
    html = """
<html><body>
语音
计费项 模型 接口说明 单价 元/万字符
同步语音合成 T2A speech-2.6-hd / speech-02-hd 3.5
注：计费项是字符数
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
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = MiniMaxMiniMaxCollector().collect(source, context)

    assert {record.model_name for record in records} == {"speech-2.6-hd", "speech-02-hd"}


def test_minimax_collector_parses_token_plan_next_data(monkeypatch) -> None:
    paygo_html = """
<html><body>
模型 输入价格 元/百万 tokens 输出价格 元/百万 tokens 缓存读取 元/百万 tokens
MiniMax-M3 ≤ 512k 输入 tokens 永久五折 4.20 2.10 16.80 8.40 0.84 0.42
</body></html>
"""
    token_plan_payload = {
        "props": {
            "pageProps": {
                "faqAnswers": [
                    {
                        "answer": (
                            "| 套餐 | 价格 | 典型 Agent 用量 |\n"
                            "| :-- | :-- | :-- |\n"
                            "| Plus | ¥49 / 月 | 3-4 个 Agent |\n"
                            "| Max | ¥119 / 月 | 4-5 个 Agent |\n"
                            "| Ultra | ¥469 / 月 | 6-7 个 Agent |\n"
                        )
                    },
                    {
                        "answer": (
                            "- **1,000 积分 = ¥7**，与开放平台 API 按量付费目录价等值。"
                        )
                    },
                ]
            }
        }
    }
    token_plan_html = (
        '<html><body><script id="__NEXT_DATA__" type="application/json">'
        f"{json.dumps(token_plan_payload, ensure_ascii=False)}"
        "</script></body></html>"
    )

    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        if "subscribe/token-plan" in url:
            return token_plan_html
        return paygo_html

    monkeypatch.setattr(
        "llm_pricing.collectors.minimax_minimax.fetch_text",
        fake_fetch_text,
    )
    source = ChannelSource(
        vendor_name="MiniMax",
        default_currency="CNY",
        channel_name="minimax",
        website_url="https://platform.minimaxi.com/docs/guides/pricing-paygo",
        collector="minimax_minimax",
        price_urls=(
            "https://platform.minimaxi.com/subscribe/token-plan?tab=api-enterprise",
        ),
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = MiniMaxMiniMaxCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["MiniMax-M3"].input_token_price == 2.1
    assert by_model["Token Plan Plus"].bill_type == "按订阅价格(月)"
    assert by_model["Token Plan Plus"].subscription_month_price == 49.0
    assert by_model["Token Plan Plus"].website_url.endswith(
        "/subscribe/token-plan?tab=api-enterprise"
    )
    assert by_model["Token Plan Ultra"].subscription_month_price == 469.0
    assert by_model["Token Plan credits"].bill_type == "按生成消耗积分(个)"
    assert by_model["Token Plan credits"].credits_unit_price == 0.007
