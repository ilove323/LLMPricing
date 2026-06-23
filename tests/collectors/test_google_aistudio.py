from datetime import datetime

from llm_pricing.collectors.google_aistudio import GoogleAistudioCollector
from llm_pricing.models import ChannelSource, RunContext


def test_google_aistudio_collector_parses_token_image_and_video_prices(monkeypatch) -> None:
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
        "llm_pricing.collectors.google_aistudio.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="aistudio",
        website_url="https://ai.google.dev/gemini-api/docs/pricing",
        collector="google_aistudio",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GoogleAistudioCollector().collect(source, context)

    short_context = next(record for record in records if record.bill_condition == "prompts<=200k")
    long_context = next(record for record in records if record.bill_condition == "prompts>200k")
    image_record = next(record for record in records if record.bill_type == "按图片生成数量(张)")
    video_record = next(record for record in records if record.bill_type == "按视频生成时长(秒)")
    assert short_context.model_name == "Gemini 3.5 Flash"
    assert short_context.input_token_price == 0.5
    assert short_context.output_token_price == 3.0
    assert short_context.traffic_type == "standard"
    assert long_context.input_token_price == 1.0
    assert long_context.output_token_price == 6.0
    assert image_record.model_name == "Imagen 4"
    assert image_record.image_gen_price == 0.04
    assert video_record.model_name == "Veo 3.1 Fast"
    assert video_record.video_duration_price == 0.15


def test_google_aistudio_collector_splits_mixed_token_and_image_table(monkeypatch) -> None:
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
        "llm_pricing.collectors.google_aistudio.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="aistudio",
        website_url="https://ai.google.dev/gemini-api/docs/pricing",
        collector="google_aistudio",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GoogleAistudioCollector().collect(source, context)

    token_record = next(
        record for record in records if record.bill_type == "按输入输出tokens(百万)"
    )
    image_record = next(record for record in records if record.bill_type == "按图片生成数量(张)")
    assert token_record.input_token_price == 0.15
    assert token_record.output_token_price is None
    assert token_record.traffic_type == "batch"
    assert image_record.image_gen_price == 0.0195
    assert image_record.bill_condition == "output_price"
