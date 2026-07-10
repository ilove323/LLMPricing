from datetime import datetime

import pytest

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
        "https://platform.kimi.com/docs/llms.txt": """
- [Kimi K2.7 Code](https://platform.kimi.com/docs/pricing/chat-k27-code.md)
- [Kimi K2.6](https://platform.kimi.com/docs/pricing/chat-k26.md)
- [Kimi K2.5](https://platform.kimi.com/docs/pricing/chat-k25.md)
- [Moonshot V1](https://platform.kimi.com/docs/pricing/chat-v1.md)
- [批量推理定价](https://platform.kimi.com/docs/pricing/batch.md)
""",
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
        "https://platform.kimi.com/docs/pricing/batch": """
<html><body>
Batch API 费用为标准模型价格的 60%。
支持 kimi-k2.7-code、kimi-k2.6 和 kimi-k2.5 模型。
</body></html>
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

    by_key = {(record.model_name, record.traffic_type): record for record in records}
    assert by_key[("kimi-k2.7-code", "standard")].currency == "CNY"
    assert by_key[("kimi-k2.7-code", "standard")].cache_read_price == 1.3
    assert by_key[("kimi-k2.7-code", "standard")].input_token_price == 6.5
    assert by_key[("kimi-k2.7-code", "standard")].output_token_price == 27.0
    assert by_key[("kimi-k2.7-code", "standard")].bill_condition == "输入tokens<=262144"
    assert by_key[("kimi-k2.7-code", "standard")].model_type == "编码推理"
    assert by_key[("kimi-k2.7-code-highspeed", "standard")].output_token_price == 54.0
    assert by_key[("kimi-k2.6", "standard")].input_token_price == 6.5
    assert by_key[("kimi-k2.5", "standard")].input_token_price == 4.0
    assert by_key[("moonshot-v1-8k", "standard")].input_token_price == 2.0
    assert by_key[("moonshot-v1-8k", "standard")].model_type == "生文"
    assert by_key[("kimi-k2.7-code", "batch")].input_token_price == 3.9
    assert by_key[("kimi-k2.7-code", "batch")].output_token_price == 16.2
    assert by_key[("kimi-k2.7-code", "batch")].website_url.endswith("/pricing/batch")
    assert ("moonshot-v1-8k", "batch") not in by_key


def test_kimi_collector_fails_instead_of_silently_skipping_a_pricing_page(
    monkeypatch,
) -> None:
    html_by_url = {
        "https://platform.kimi.com/docs/pricing/chat": "<html></html>",
        "https://platform.kimi.com/docs/llms.txt": (
            "[Kimi K2.7](https://platform.kimi.com/docs/pricing/chat-k27.md)\n"
            "[Kimi K2.6](https://platform.kimi.com/docs/pricing/chat-k26.md)"
        ),
        "https://platform.kimi.com/docs/pricing/chat-k27": (
            '<script>rows: [["kimi-k2.7", "1M tokens", "¥1", "¥2", '
            '"¥3", "262,144 tokens"]]</script>'
        ),
    }

    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        if url.endswith("chat-k26"):
            raise TimeoutError("network timeout")
        return html_by_url[url]

    monkeypatch.setattr(
        "llm_pricing.collectors.kimi_kimi.fetch_text",
        fake_fetch_text,
    )
    source = ChannelSource(
        vendor_name="Kimi",
        default_currency="CNY",
        channel_name="kimi",
        website_url="https://platform.kimi.com/docs/pricing/chat",
        collector="kimi_kimi",
    )

    with pytest.raises(RuntimeError, match="chat-k26"):
        KimiKimiCollector().collect(source, _context())


def test_kimi_collector_fetches_configured_price_urls_not_listed_by_index(
    monkeypatch,
) -> None:
    configured_url = "https://platform.kimi.com/docs/pricing/chat-k27-code"
    html_by_url = {
        "https://platform.kimi.com/docs/pricing/chat": "<html></html>",
        "https://platform.kimi.com/docs/llms.txt": "",
        configured_url: (
            '<script>rows: [["kimi-k2.7-code", "1M tokens", "¥1.30", '
            '"¥6.50", "¥27.00", "262,144 tokens"]]</script>'
        ),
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
        price_urls=(configured_url,),
    )

    records = KimiKimiCollector().collect(source, _context())

    assert len(records) == 1
    assert records[0].model_name == "kimi-k2.7-code"
    assert records[0].website_url == configured_url


def _context() -> RunContext:
    return RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))
