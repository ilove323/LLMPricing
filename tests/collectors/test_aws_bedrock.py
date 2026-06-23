from datetime import datetime

from llm_pricing.collectors.anthropic_awsbedrock import (
    AnthropicAwsBedrockCollector,
)
from llm_pricing.collectors.deepseek_awsbedrock import DeepSeekAwsBedrockCollector
from llm_pricing.collectors.openai_awsbedrock import OpenAIAwsBedrockCollector
from llm_pricing.models import ChannelSource, RunContext

AWS_HTML = """
<html><body>
  <table>
    <tr>
      <th>Provider</th><th>Model Name</th><th>Regions</th>
      <th>Price per 1M input tokens</th><th>Price per 1M output tokens</th>
      <th>Price per 1M input tokens (batch)</th><th>Price per 1M output tokens (batch)</th>
      <th>Price per 1M input tokens (cache write)</th>
      <th>Price per 1M input tokens (cache read)</th>
    </tr>
    <tr>
      <td>Anthropic</td><td>Claude Sonnet 4.5</td><td>US East</td>
      <td>$3.00</td><td>$15.00</td><td>$1.50</td><td>$7.50</td><td>$3.75</td><td>$0.30</td>
    </tr>
  </table>
  <table>
    <tr>
      <th>DeepSeek models</th>
      <th>Price per 1M input tokens</th>
      <th>Price per 1M output tokens</th>
    </tr>
    <tr><td>DeepSeek v3.2</td><td>$0.62</td><td>$1.85</td></tr>
  </table>
  <table>
    <tr>
      <th>OpenAI models</th><th>Price per 1M input tokens</th>
      <th>Price per 1M cached input tokens</th><th>Price per 1M output tokens</th>
    </tr>
    <tr><td>GPT-5.5</td><td>$5.50</td><td>$0.55</td><td>$33.00</td></tr>
  </table>
</body></html>
"""

AWS_COMPONENT_HTML = """
<html><body>
  <div
    data-pricing-endpoint="https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps"
    data-pricing-markup="&lt;h2&gt;Global Cross-region Inference&lt;/h2&gt;
      &lt;table&gt;
        &lt;tr&gt;
          &lt;th&gt;Anthropic models&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens&lt;/th&gt;
          &lt;th&gt;Price per 1M output tokens&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens (batch)&lt;/th&gt;
          &lt;th&gt;Price per 1M output tokens (batch)&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens (5m cache write)&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens (1h cache write)&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens (cache read)&lt;/th&gt;
        &lt;/tr&gt;
        &lt;tr&gt;
          &lt;td&gt;Claude Sonnet 4.6&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!input-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!output-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!batch-input-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!batch-output-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!cache-5m-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!cache-1h-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!cache-read-token}&lt;/td&gt;
        &lt;/tr&gt;
      &lt;/table&gt;"
  ></div>
</body></html>
"""

AWS_PRICING_JSON = """
{
  "manifest": {"currencyCode": "USD"},
  "sets": {},
  "regions": {
    "US East (N. Virginia)": {
      "input-token": {"price": "3.0000000000"},
      "output-token": {"price": "15.0000000000"},
      "batch-input-token": {"price": "1.5000000000"},
      "batch-output-token": {"price": "7.5000000000"},
      "cache-5m-token": {"price": "3.7500000000"},
      "cache-1h-token": {"price": "6.0000000000"},
      "cache-read-token": {"price": "0.3000000000"}
    }
  }
}
"""


def test_anthropic_aws_bedrock_collector_parses_standard_batch_and_cache(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.aws_bedrock.fetch_text",
        lambda url, timeout_seconds: AWS_HTML,
    )
    records = AnthropicAwsBedrockCollector().collect(_source("Anthropic"), _context())

    standard = next(record for record in records if record.traffic_type == "standard")
    batch = next(record for record in records if record.traffic_type == "batch")
    assert standard.model_name == "Claude Sonnet 4.5"
    assert standard.input_token_price == 3.0
    assert standard.cache_creation_price == 3.75
    assert standard.cache_read_price == 0.3
    assert batch.input_token_price == 1.5
    assert batch.output_token_price == 7.5


def test_anthropic_aws_bedrock_collector_parses_pricing_component(monkeypatch) -> None:
    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        if url.endswith("/bedrockfoundationmodels/USD/current/bedrockfoundationmodels.json"):
            return AWS_PRICING_JSON
        return AWS_COMPONENT_HTML

    monkeypatch.setattr("llm_pricing.collectors.aws_bedrock.fetch_text", fake_fetch_text)
    records = AnthropicAwsBedrockCollector().collect(_source("Anthropic"), _context())

    standard = next(record for record in records if record.traffic_type == "standard")
    batch = next(record for record in records if record.traffic_type == "batch")
    assert standard.model_name == "Claude Sonnet 4.6"
    assert standard.bill_condition == "global_cross_region_inference"
    assert standard.input_token_price == 3.0
    assert standard.output_token_price == 15.0
    assert standard.cache_creation_5m_price == 3.75
    assert standard.cache_creation_1h_price == 6.0
    assert standard.cache_read_price == 0.3
    assert batch.input_token_price == 1.5
    assert batch.output_token_price == 7.5


def test_openai_aws_bedrock_collector_parses_openai_models(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.aws_bedrock.fetch_text",
        lambda url, timeout_seconds: AWS_HTML,
    )
    records = OpenAIAwsBedrockCollector().collect(_source("OpenAI"), _context())

    assert len(records) == 1
    assert records[0].model_name == "GPT-5.5"
    assert records[0].input_token_price == 5.5
    assert records[0].cache_read_price == 0.55
    assert records[0].output_token_price == 33.0


def test_deepseek_aws_bedrock_collector_parses_deepseek_models(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.aws_bedrock.fetch_text",
        lambda url, timeout_seconds: AWS_HTML,
    )
    records = DeepSeekAwsBedrockCollector().collect(_source("DeepSeek"), _context())

    assert len(records) == 1
    assert records[0].model_name == "DeepSeek v3.2"
    assert records[0].input_token_price == 0.62
    assert records[0].output_token_price == 1.85


def _source(vendor_name: str) -> ChannelSource:
    return ChannelSource(
        vendor_name=vendor_name,
        default_currency="USD",
        channel_name="awsbedrock",
        website_url="https://aws.amazon.com/bedrock/pricing/",
        collector=f"{vendor_name.lower()}_awsbedrock",
    )


def _context() -> RunContext:
    return RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))
