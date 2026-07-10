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
    <tr>
      <td>GPT-5 Codex Global</td>
      <td>
        Input: <span class="price-data" data-amount='{"regional":{"us-east":1.5}}'>$-</span>
        Output: <span class="price-data" data-amount='{"regional":{"us-east":12.0}}'>$-</span>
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
    codex = next(record for record in records if record.model_name == "GPT-5 Codex")
    batch = next(record for record in records if record.traffic_type == "batch")
    assert standard.model_name == "GPT-5"
    assert standard.bill_condition == "部署类型: Global"
    assert standard.input_token_price == 1.25
    assert standard.cache_read_price == 0.125
    assert standard.output_token_price == 10.0
    assert codex.model_type == "编码推理"
    assert batch.input_token_price == 0.625
    assert batch.output_token_price == 5.0


def test_openai_azurefoundry_collector_keeps_distinct_regional_prices(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr><th>Model</th><th>Pricing (1M Tokens)</th></tr>
    <tr>
      <td>GPT-5.4 (&lt;272k context length) Data Zone</td>
      <td>
        Input:
        <span data-amount='{"regional":{"us-east":2.75,"australia-east":3.0}}'>$-</span>
        Cached Input:
        <span data-amount='{"regional":{"us-east":0.275,"australia-east":0.3}}'>$-</span>
        Output:
        <span data-amount='{"regional":{"us-east":16.5,"australia-east":18.0}}'>$-</span>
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
        channel_name="azure",
        website_url="https://azure.microsoft.com/en-us/pricing/details/azure-openai/",
        collector="openai_azurefoundry",
    )
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = OpenAIAzureFoundryCollector().collect(source, context)

    assert len(records) == 2
    assert {record.model_name for record in records} == {"GPT-5.4"}
    by_input = {record.input_token_price: record for record in records}
    assert by_input[2.75].output_token_price == 16.5
    assert by_input[2.75].bill_condition == (
        "部署类型: Data Zone; 上下文tokens<272k; 区域: us-east"
    )
    assert by_input[3.0].cache_read_price == 0.3
    assert by_input[3.0].bill_condition == (
        "部署类型: Data Zone; 上下文tokens<272k; 区域: australia-east"
    )


def test_openai_azurefoundry_collector_handles_fine_tuning_rowspans(monkeypatch) -> None:
    html = """
<html><body>
  <table>
    <tr><th>Model</th><th></th><th>Pricing</th></tr>
    <tr>
      <td rowspan="2">o4-mini (Reinforcement fine-tuning)</td>
      <td>Regional</td>
      <td>
        Input: <span data-amount='{"regional":{"us-east":1.21}}'>$-</span>
        Output: <span data-amount='{"regional":{"us-east":4.84}}'>$-</span>
        Training: <span data-amount='{"regional":{"us-east":110}}'>$-</span>
        Hosting: <span data-amount='{"regional":{"us-east":1.7}}'>$-</span>
      </td>
    </tr>
    <tr>
      <td>Global</td>
      <td>
        Input: <span data-amount='{"regional":{"us-east":1.1}}'>$-</span>
        Output: <span data-amount='{"regional":{"us-east":4.4}}'>$-</span>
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
        channel_name="azure",
        website_url="https://azure.microsoft.com/en-us/pricing/details/azure-openai/",
        collector="openai_azurefoundry",
    )
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = OpenAIAzureFoundryCollector().collect(source, context)

    assert len(records) == 2
    by_condition = {record.bill_condition: record for record in records}
    assert set(by_condition) == {"部署类型: Regional", "部署类型: Global"}
    assert by_condition["部署类型: Regional"].model_type == "微调"
    assert by_condition["部署类型: Regional"].input_token_price == 1.21
    assert by_condition["部署类型: Regional"].output_token_price == 4.84
    assert by_condition["部署类型: Regional"].cache_read_price is None
    assert by_condition["部署类型: Global"].input_token_price == 1.1


def test_openai_azurefoundry_collector_deduplicates_repeated_official_rows(
    monkeypatch,
) -> None:
    row = """
    <tr>
      <td>GPT-4o-2024-08-06 Global</td>
      <td>
        Input: <span data-amount='{"regional":{"us-east":2.5}}'>$-</span>
        Output: <span data-amount='{"regional":{"us-east":10}}'>$-</span>
      </td>
    </tr>
"""
    html = f"""
<html><body><table>
  <tr><th>Model</th><th>Pricing (1M Tokens)</th></tr>
  {row}
  {row}
</table></body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.openai_azurefoundry.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="OpenAI",
        default_currency="USD",
        channel_name="azure",
        website_url="https://azure.microsoft.com/en-us/pricing/details/azure-openai/",
        collector="openai_azurefoundry",
    )
    context = RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0))

    records = OpenAIAzureFoundryCollector().collect(source, context)

    assert len(records) == 1
