from datetime import datetime

from llm_pricing.collectors.google_google import GoogleGoogleCollector
from llm_pricing.models import ChannelSource, RunContext


def test_google_google_collector_parses_token_image_and_video_prices(monkeypatch) -> None:
    html = """
<html><body>
  <h2>Gemini 3.5 Flash</h2>
  <h3>Standard</h3>
  <table>
    <tr><th></th><th>Free Tier</th><th>Paid Tier, per 1M tokens in USD</th></tr>
    <tr>
      <td>Input price</td><td>Free</td>
      <td>$0.50, prompts <= 200k tokens $1.00, prompts > 200k tokens</td>
    </tr>
    <tr>
      <td>Output price</td><td>Free</td>
      <td>$3.00, prompts <= 200k tokens $6.00, prompts > 200k tokens</td>
    </tr>
  </table>
  <h2>Imagen 4</h2>
  <table>
    <tr><th></th><th>Free Tier</th><th>Paid Tier, per image in USD</th></tr>
    <tr><td>Image output</td><td>Free</td><td>$0.04 per image</td></tr>
  </table>
  <h2>Veo 3.1</h2>
  <table>
    <tr><th></th><th>Free Tier</th><th>Paid Tier, per second in USD</th></tr>
    <tr><td>Veo 3.1 Fast</td><td>Free</td><td>$0.15</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_google.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="google",
        website_url="https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn",
        collector="google_google",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GoogleGoogleCollector().collect(source, context)

    short_context = next(
        record for record in records if record.bill_condition == "输入tokens<=200k"
    )
    long_context = next(record for record in records if record.bill_condition == "输入tokens>200k")
    image_record = next(record for record in records if record.bill_type == "按图片生成数量(张)")
    video_record = next(record for record in records if record.bill_type == "按视频生成时长(秒)")
    assert short_context.model_name == "Gemini 3.5 Flash"
    assert short_context.channel_name == "google"
    assert short_context.input_token_price == 0.5
    assert short_context.output_token_price == 3.0
    assert short_context.traffic_type == "standard"
    assert long_context.input_token_price == 1.0
    assert long_context.output_token_price == 6.0
    assert image_record.model_name == "Imagen 4"
    assert image_record.image_gen_price == 0.04
    assert video_record.model_name == "Veo 3.1 Fast"
    assert video_record.video_duration_price == 0.15


def test_google_google_collector_splits_mixed_token_and_image_table(monkeypatch) -> None:
    html = """
<html><body>
  <h2>Gemini 2.5 Flash Image</h2>
  <h3>Batch</h3>
  <table>
    <tr><th></th><th>Free Tier</th><th>Paid Tier, per 1M tokens in USD</th></tr>
    <tr><td>Input price</td><td>Not available</td><td>$0.15 (text / image)</td></tr>
    <tr><td>Output price</td><td>Not available</td><td>$0.0195 per image</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_google.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="google",
        website_url="https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn",
        collector="google_google",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GoogleGoogleCollector().collect(source, context)

    token_record = next(
        record for record in records if record.bill_type == "按输入输出tokens(百万)"
    )
    image_record = next(record for record in records if record.bill_type == "按图片生成数量(张)")
    assert token_record.input_token_price == 0.15
    assert token_record.output_token_price is None
    assert token_record.traffic_type == "batch"
    assert image_record.image_gen_price == 0.0195
    assert image_record.bill_condition == "Output price"


def test_google_google_collector_marks_embedding_as_vector_model(monkeypatch) -> None:
    html = """
<html><body>
  <h2>Gemini Embedding</h2>
  <table>
    <tr><th></th><th>Free Tier</th><th>Paid Tier, per 1M tokens in USD</th></tr>
    <tr><td>Input price</td><td>Free</td><td>$0.15</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_google.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="google",
        website_url="https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn",
        collector="google_google",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GoogleGoogleCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].model_name == "Gemini Embedding"
    assert records[0].model_type == "向量"
    assert records[0].input_token_price == 0.15


def test_google_google_collector_parses_chinese_gemini_api_page(monkeypatch) -> None:
    html = """
<html><body>
  <h2>Gemini 3.1 Flash-Lite</h2>
  <h3>标准</h3>
  <table>
    <tr><th></th><th>免费层级</th><th>付费层级（美元/100 万个 token）</th></tr>
    <tr>
      <td>输入价格</td><td>免费</td>
      <td>0.25 美元（文本 / 图片 / 视频） 0.50 美元（音频）</td>
    </tr>
    <tr><td>输出价格（包括思考 token）</td><td>免费</td><td>$1.50</td></tr>
    <tr>
      <td>上下文缓存价格</td><td>不可用</td>
      <td>
        0.025 美元（文本/图片/视频） 0.05 美元（音频）
        1.00 美元/100 万个 token/小时（存储价格）
      </td>
    </tr>
  </table>
  <h2>Imagen 4</h2>
  <table>
    <tr><th></th><th>免费层级</th><th>付费层级（美元/张图片）</th></tr>
    <tr><td>Imagen 4 Standard 图片价格</td><td>不可用</td><td>$0.04</td></tr>
  </table>
  <h2>Veo 3.1</h2>
  <table>
    <tr><th></th><th>免费层级</th><th>付费层级（美元/秒）</th></tr>
    <tr>
      <td>Veo 3.1 Fast 视频（含音频）价格（默认）</td>
      <td>不可用</td>
      <td>0.10 美元 (720p) 0.12 美元 (1080p) 0.30 美元 (4k)</td>
    </tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_google.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="google",
        website_url="https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn",
        collector="google_google",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GoogleGoogleCollector().collect(source, context)

    token_record = next(
        record for record in records if record.bill_type == "按输入输出tokens(百万)"
    )
    image_record = next(record for record in records if record.bill_type == "按图片生成数量(张)")
    video_records = [
        record for record in records if record.bill_type == "按视频生成时长(秒)"
    ]
    assert token_record.model_name == "Gemini 3.1 Flash-Lite"
    assert token_record.traffic_type == "standard"
    assert token_record.input_token_price == 0.25
    assert token_record.input_audio_price == 0.5
    assert token_record.output_token_price == 1.5
    assert token_record.cache_read_price == 0.025
    assert image_record.model_name == "Imagen 4"
    assert image_record.image_gen_price == 0.04
    assert {record.model_name for record in video_records} == {
        "Veo 3.1 Fast 720p",
        "Veo 3.1 Fast 1080p",
        "Veo 3.1 Fast 4k",
    }
    assert {record.bill_condition for record in video_records} == {
        "视频（含音频）价格（默认）"
    }
    assert {record.video_duration_price for record in video_records} == {0.1, 0.12, 0.3}


def test_google_google_uses_veo_heading_when_video_row_is_generic(monkeypatch) -> None:
    html = """
<html><body>
  <h2>Veo 2</h2>
  <h3>批量</h3>
  <table>
    <tr><th></th><th>免费层级</th><th>付费层级（美元/秒）</th></tr>
    <tr><td>视频价格</td><td>不可用</td><td>$0.35</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_google.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="google",
        website_url="https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn",
        collector="google_google",
    )
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = GoogleGoogleCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].model_name == "Veo 2"
    assert records[0].bill_condition == "视频价格"
    assert records[0].traffic_type == "batch"


def test_google_google_does_not_inherit_traffic_from_previous_model(monkeypatch) -> None:
    html = """
<html><body>
  <h2>Gemini 2.0 Flash</h2>
  <h3>批量</h3>
  <table>
    <tr><th></th><th>免费层级</th><th>付费层级（美元/100 万个 token）</th></tr>
    <tr><td>输入价格</td><td>不可用</td><td>$0.1</td></tr>
  </table>
  <h2>Veo 3.1</h2>
  <table>
    <tr><th></th><th>免费层级</th><th>付费层级（美元/秒）</th></tr>
    <tr><td>Veo 3.1 Fast 视频价格</td><td>不可用</td><td>$0.1</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_google.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="google",
        website_url="https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn",
        collector="google_google",
    )
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = GoogleGoogleCollector().collect(source, context)

    video = next(record for record in records if record.model_name == "Veo 3.1 Fast")
    assert video.traffic_type == "standard"
