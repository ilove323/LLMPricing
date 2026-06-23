from datetime import datetime

from llm_pricing.collectors.deepseek_deepseek import DeepSeekDeepSeekCollector
from llm_pricing.models import ChannelSource, RunContext


def test_deepseek_collector_parses_models_and_pricing_table(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr><th>MODEL</th><th>deepseek-v4-flash</th><th>deepseek-v4-pro</th></tr>
    <tr><td>PRICING 1M INPUT TOKENS (CACHE HIT)</td><td>$0.0028</td><td>$0.003625</td></tr>
    <tr><td>1M INPUT TOKENS (CACHE MISS)</td><td>$0.14</td><td>$0.435</td></tr>
    <tr><td>1M OUTPUT TOKENS</td><td>$0.28</td><td>$0.87</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.deepseek_deepseek.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="DeepSeek",
        default_currency="USD",
        channel_name="deepseek",
        website_url="https://api-docs.deepseek.com/quick_start/pricing",
        collector="deepseek_deepseek",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = DeepSeekDeepSeekCollector().collect(source, context)

    flash = next(record for record in records if record.model_name == "deepseek-v4-flash")
    pro = next(record for record in records if record.model_name == "deepseek-v4-pro")
    assert flash.input_token_price == 0.14
    assert flash.cache_read_price == 0.0028
    assert flash.output_token_price == 0.28
    assert pro.input_token_price == 0.435
    assert pro.output_token_price == 0.87
