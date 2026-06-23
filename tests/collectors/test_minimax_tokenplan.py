from datetime import datetime

from llm_pricing.collectors.minimax_tokenplan import MiniMaxTokenplanCollector
from llm_pricing.models import ChannelSource, RunContext


def test_minimax_tokenplan_collector_parses_credit_unit_price(monkeypatch) -> None:
    html = """
<html><body>
  <h2>Credits Packages</h2>
  <table>
    <tr><th>Price</th><th>Credits received</th></tr>
    <tr><td>$5</td><td>5,000 credits</td></tr>
    <tr><td>$25</td><td>25,000 credits</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.minimax_tokenplan.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="MiniMax",
        default_currency="USD",
        channel_name="tokenplan",
        website_url="https://platform.minimax.io/docs/guides/pricing-token-plan",
        collector="minimax_tokenplan",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = MiniMaxTokenplanCollector().collect(source, context)

    assert len(records) == 2
    assert records[0].model_name == "Credits Package"
    assert records[0].bill_type == "按生成消耗积分(个)"
    assert records[0].bill_condition == "5000_credits"
    assert records[0].credits_unit_price == 0.001
