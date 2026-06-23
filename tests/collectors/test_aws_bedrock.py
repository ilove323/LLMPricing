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
