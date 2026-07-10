from datetime import datetime

from llm_pricing.collectors.anthropic_vertexai import AnthropicVertexAICollector
from llm_pricing.models import ChannelSource, RunContext

GOOGLE_CLOUD_CLAUDE_HTML = """
<html><body>
  <h2>Anthropic 的 Claude 模型</h2>
  <h3>全球</h3>
  <table>
    <tr>
      <th>模型</th>
      <th>价格（/100 万个 token）=&lt; 20 万个输入 token</th>
      <th>价格（/100 万个 token）&gt; 20 万个输入 token</th>
    </tr>
    <tr>
      <td>Claude Sonnet 4.6</td>
      <td>
        输入：$3.00 输出：$15.00 批量输入：$1.50 批量输出：$7.50
        5 分钟缓存写入：$3.75 1 小时缓存写入：$6.00 缓存命中：$0.30
        5 分钟批量缓存写入：$1.88 1 小时批量缓存写入：$3.00 批量缓存命中：$0.15
      </td>
      <td>输入：$3.00 输出：$15.00 5 分钟缓存写入：$3.75 1 小时缓存写入：$6.00 缓存命中：$0.30</td>
    </tr>
    <tr>
      <td>Claude Opus 4（已弃用）</td>
      <td>输入：$15.00 输出：$75.00</td>
      <td>-</td>
    </tr>
  </table>
</body></html>
"""


def test_anthropic_vertexai_collector_parses_claude_tables(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.anthropic_vertexai.fetch_text",
        lambda url, timeout_seconds: GOOGLE_CLOUD_CLAUDE_HTML,
    )
    records = AnthropicVertexAICollector().collect(_source(), _context())

    le_standard = next(
        record
        for record in records
        if record.traffic_type == "standard"
        and record.bill_condition == "全球; 输入tokens<=200k"
    )
    le_batch = next(
        record
        for record in records
        if record.traffic_type == "batch"
        and record.bill_condition == "全球; 输入tokens<=200k"
    )
    gt_standard = next(
        record
        for record in records
        if record.traffic_type == "standard"
        and record.bill_condition == "全球; 输入tokens>200k"
    )

    assert le_standard.channel_name == "vertexai"
    assert le_standard.model_name == "Claude Sonnet 4.6"
    assert le_standard.input_token_price == 3.0
    assert le_standard.output_token_price == 15.0
    assert le_standard.cache_creation_5m_price == 3.75
    assert le_standard.cache_creation_1h_price == 6.0
    assert le_standard.cache_creation_price is None
    assert le_standard.cache_read_price == 0.3
    assert le_batch.input_token_price == 1.5
    assert le_batch.output_token_price == 7.5
    assert le_batch.cache_creation_5m_price == 1.88
    assert le_batch.cache_creation_1h_price == 3.0
    assert le_batch.cache_creation_price is None
    assert le_batch.cache_read_price == 0.15
    assert gt_standard.input_token_price == 3.0
    assert gt_standard.output_token_price == 15.0
    deprecated = next(record for record in records if record.model_name == "Claude Opus 4")
    assert deprecated.bill_condition == "全球; 输入tokens<=200k; 已弃用"


def _source() -> ChannelSource:
    return ChannelSource(
        vendor_name="Anthropic",
        default_currency="USD",
        channel_name="vertexai",
        website_url="https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn#claude-models",
        collector="anthropic_vertexai",
    )


def _context() -> RunContext:
    return RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))
