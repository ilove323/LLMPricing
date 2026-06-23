from datetime import datetime

from llm_pricing.collectors.minimax_minimax import MiniMaxMiniMaxCollector
from llm_pricing.models import ChannelSource, RunContext


def test_minimax_collector_parses_token_char_video_and_image_prices(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr><th>Model</th><th>Input</th><th>Output</th><th>Prompt caching Read</th></tr>
    <tr>
      <td>MiniMax-M1</td><td>$0.60 $0.30 / M tokens</td>
      <td>$2.40 $1.20 / M tokens</td><td>$0.30 / M tokens</td>
    </tr>
  </table>
  <table>
    <tr><th>API</th><th>Model</th><th>Price</th></tr>
    <tr><td>T2A</td><td>speech-02-hd</td><td>$100/M characters</td></tr>
  </table>
  <table>
    <tr><th>Model</th><th>Price</th></tr>
    <tr><td>video-01</td><td>$0.19 per 768P, 6s video</td></tr>
  </table>
  <table>
    <tr><th>Model</th><th>Price</th></tr>
    <tr><td>image-01</td><td>$0.0035 per image</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.minimax_minimax.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="MiniMax",
        default_currency="USD",
        channel_name="minimax",
        website_url="https://platform.minimax.io/docs/guides/pricing-paygo",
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
