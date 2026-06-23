from datetime import datetime

from llm_pricing.collectors.openai_azurefoundry import OpenAIAzureFoundryCollector
from llm_pricing.models import ChannelSource, RunContext


def test_openai_azurefoundry_collector_reads_azure_price_data(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr><th>Model</th><th>Pricing (1M Tokens)</th><th>Pricing with Batch API (1M Tokens)</th></tr>
    <tr>
      <td>GPT-5 Global</td>
      <td>
        Input: <span class="price-data" data-amount='{"regional":{"us-east":1.25}}'>$-</span>
        Cached Input:
        <span class="price-data" data-amount='{"regional":{"us-east":0.125}}'>$-</span>
        Output: <span class="price-data" data-amount='{"regional":{"us-east":10.0}}'>$-</span>
      </td>
      <td>
        Input: <span class="price-data" data-amount='{"regional":{"us-east":0.625}}'>$-</span>
        Cached Input:
        <span class="price-data" data-amount='{"regional":{"us-east":0.0625}}'>$-</span>
        Output: <span class="price-data" data-amount='{"regional":{"us-east":5.0}}'>$-</span>
      </td>
    </tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.openai_azurefoundry.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="OpenAI",
        default_currency="USD",
        channel_name="azurefoundry",
        website_url="https://azure.microsoft.com/en-us/pricing/details/azure-openai/",
        collector="openai_azurefoundry",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = OpenAIAzureFoundryCollector().collect(source, context)

    standard = next(record for record in records if record.traffic_type == "standard")
    batch = next(record for record in records if record.traffic_type == "batch")
    assert standard.model_name == "GPT-5 Global"
    assert standard.input_token_price == 1.25
    assert standard.cache_read_price == 0.125
    assert standard.output_token_price == 10.0
    assert batch.input_token_price == 0.625
    assert batch.output_token_price == 5.0
