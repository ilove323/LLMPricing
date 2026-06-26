from datetime import datetime

from llm_pricing.collectors.kimi_kimi import KimiKimiCollector
from llm_pricing.models import ChannelSource, RunContext


def test_kimi_collector_parses_model_pricing_tables(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr>
      <th>Model</th><th>Billing Unit</th><th>Input Price (Cache Hit)</th>
      <th>Input Price (Cache Miss)</th><th>Output Price</th><th>Context Window</th>
    </tr>
    <tr>
      <td>kimi-k2.7-code</td><td>1M tokens</td><td>$0.19</td>
      <td>$0.95</td><td>$4.00</td><td>262,144 tokens</td>
    </tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.kimi_kimi.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Kimi",
        default_currency="CNY",
        channel_name="kimi",
        website_url="https://platform.kimi.com/docs/pricing/chat",
        collector="kimi_kimi",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = KimiKimiCollector().collect(source, context)

    record = records[0]
    assert record.model_name == "kimi-k2.7-code"
    assert record.input_token_price == 0.95
    assert record.cache_read_price == 0.19
    assert record.output_token_price == 4.0
    assert record.bill_condition == "输入tokens<=262144"


def test_kimi_collector_parses_official_mdx_doctable_rows(monkeypatch) -> None:
    html_by_url = {
        "https://platform.kimi.com/docs/pricing/chat": "<html></html>",
        "https://platform.kimi.com/docs/pricing/chat-k27-code": """
<script>
rows: [["kimi-k2.7-code", "1M tokens", "¥1.30", "¥6.50", "¥27.00", "262,144 tokens"],
["kimi-k2.7-code-highspeed", "1M tokens", "¥2.60", "¥13.00", "¥54.00", "262,144 tokens"]]
</script>
""",
        "https://platform.kimi.com/docs/pricing/chat-k26": """
<script>rows: [["kimi-k2.6", "1M tokens", "¥1.10", "¥6.50", "¥27.00", "262,144 tokens"]]</script>
""",
        "https://platform.kimi.com/docs/pricing/chat-k25": """
<script>rows: [["kimi-k2.5", "1M tokens", "¥0.70", "¥4.00", "¥21.00", "262,144 tokens"]]</script>
""",
        "https://platform.kimi.com/docs/pricing/chat-v1": """
<script>
rows: [["moonshot-v1-8k", "1M tokens", "¥2.00", "¥10.00", "8,192 tokens"],
["moonshot-v1-32k", "1M tokens", "¥5.00", "¥20.00", "32,768 tokens"]]
</script>
""",
    }

    monkeypatch.setattr(
        "llm_pricing.collectors.kimi_kimi.fetch_text",
        lambda url, timeout_seconds: html_by_url[url],
    )
    source = ChannelSource(
        vendor_name="Kimi",
        default_currency="CNY",
        channel_name="kimi",
        website_url="https://platform.kimi.com/docs/pricing/chat",
        collector="kimi_kimi",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = KimiKimiCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["kimi-k2.7-code"].currency == "CNY"
    assert by_model["kimi-k2.7-code"].cache_read_price == 1.3
    assert by_model["kimi-k2.7-code"].input_token_price == 6.5
    assert by_model["kimi-k2.7-code"].output_token_price == 27.0
    assert by_model["kimi-k2.7-code"].bill_condition == "输入tokens<=262144"
    assert by_model["kimi-k2.7-code"].model_type == "编码推理"
    assert by_model["kimi-k2.7-code-highspeed"].output_token_price == 54.0
    assert by_model["kimi-k2.6"].input_token_price == 6.5
    assert by_model["kimi-k2.5"].input_token_price == 4.0
    assert by_model["moonshot-v1-8k"].input_token_price == 2.0
    assert by_model["moonshot-v1-8k"].model_type == "生文"
