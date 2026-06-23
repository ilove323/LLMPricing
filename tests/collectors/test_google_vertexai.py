from datetime import datetime

from llm_pricing.collectors.google_vertexai import GoogleVertexAICollector
from llm_pricing.models import ChannelSource, RunContext

GOOGLE_CLOUD_GEMINI_HTML = """
<html><body>
  <h2>Gemini 3</h2>
  <h3>标准</h3>
  <table>
    <tr>
      <th>模型</th><th>类型</th>
      <th>价格（/100 万个 token）&lt;= 20 万个输入 token</th>
      <th>价格（/100 万个 token）&gt; 20 万个输入 token</th>
      <th>价格（/100 万个 token）&lt;= 20 万个 缓存 输入 token</th>
      <th>价格（/100 万个 token）&gt; 20 万个 缓存 输入 token</th>
    </tr>
    <tr><td>Gemini 3.5 Flash</td></tr>
    <tr>
      <td>输入（文本、图片、视频、音频）</td>
      <td>$1.50（全球） $1.65（非全球）</td>
      <td>$2.50（全球） $2.75（非全球）</td>
      <td>$0.15（全球） $0.165（非全球）</td>
      <td>$0.25（全球） $0.275（非全球）</td>
    </tr>
    <tr>
      <td>文本输出（回答和推理）</td>
      <td>9.00 美元（全球） 9.90 美元（非全球）</td>
      <td>12.00 美元（全球） 13.20 美元（非全球）</td>
      <td>不适用</td><td>不适用</td>
    </tr>
  </table>
  <h3>优先级</h3>
  <table>
    <tr>
      <th>模型</th><th>类型</th>
      <th>价格（/100 万个 token）&lt;= 20 万个输入 token（优先级）</th>
      <th>价格（/100 万个 token）&gt; 20 万个输入 token（优先级）</th>
    </tr>
    <tr><td>Gemini 3 Pro 预览版</td></tr>
    <tr><td>输入（文本、图片、视频、音频）</td><td>$3.6</td><td>$7.2</td></tr>
    <tr><td>文本输出（回答和推理）</td><td>$21.6</td><td>$32.4</td></tr>
  </table>
</body></html>
"""


def test_google_vertexai_collector_parses_cloud_gemini_token_tables(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: GOOGLE_CLOUD_GEMINI_HTML,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())

    global_short = next(
        record
        for record in records
        if record.model_name == "Gemini 3.5 Flash"
        and record.bill_condition == "global_le_200k_input_tokens"
    )
    non_global_short = next(
        record
        for record in records
        if record.model_name == "Gemini 3.5 Flash"
        and record.bill_condition == "non_global_le_200k_input_tokens"
    )
    priority_long = next(
        record
        for record in records
        if record.model_name == "Gemini 3 Pro 预览版"
        and record.traffic_type == "priority"
        and record.bill_condition == "gt_200k_input_tokens"
    )

    assert global_short.channel_name == "vertexai"
    assert global_short.input_token_price == 1.5
    assert global_short.output_token_price == 9.0
    assert global_short.cache_read_price == 0.15
    assert non_global_short.input_token_price == 1.65
    assert non_global_short.output_token_price == 9.9
    assert non_global_short.cache_read_price == 0.165
    assert priority_long.input_token_price == 7.2
    assert priority_long.output_token_price == 32.4


def test_google_vertexai_collector_parses_token_and_batch_columns(monkeypatch) -> None:
    html = """
<html><body>
  <h3>基于 token 的定价</h3>
  <table>
    <tr><th>模型</th><th>类型</th><th>价格</th><th>使用 Batch API 的价格</th></tr>
    <tr><td>Gemini 2.0 Flash</td></tr>
    <tr><td>100 万个输入 token</td><td>$0.15</td><td>$0.075</td></tr>
    <tr><td>100 万个输入音频 token</td><td>$1.00</td><td>$0.50</td></tr>
    <tr><td>100 万个输出文本 token</td><td>$0.60</td><td>$0.30</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())

    standard = next(record for record in records if record.traffic_type == "standard")
    batch = next(record for record in records if record.traffic_type == "batch")
    assert standard.model_name == "Gemini 2.0 Flash"
    assert standard.input_token_price == 0.15
    assert standard.input_audio_price == 1.0
    assert standard.output_token_price == 0.6
    assert batch.input_token_price == 0.075
    assert batch.input_audio_price == 0.5
    assert batch.output_token_price == 0.3


def _source() -> ChannelSource:
    return ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="vertexai",
        website_url="https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn",
        collector="google_vertexai",
    )


def _context() -> RunContext:
    return RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))
