from datetime import datetime

import pytest

from llm_pricing.collectors.anthropic_awsbedrock import (
    AnthropicAwsBedrockCollector,
)
from llm_pricing.collectors.aws_bedrock import _human_condition, _provider_model_type
from llm_pricing.collectors.deepseek_awsbedrock import DeepSeekAwsBedrockCollector
from llm_pricing.collectors.meta_awsbedrock import MetaAwsBedrockCollector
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

AWS_TIER_COMPONENT_HTML = """
<html><body>
  <div
    data-pricing-endpoint="https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps"
    data-pricing-markup="&lt;h2&gt;Priority tier pricing&lt;/h2&gt;
      &lt;table&gt;
        &lt;tr&gt;
          &lt;th&gt;OpenAI models&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens&lt;/th&gt;
          &lt;th&gt;Price per 1M output tokens&lt;/th&gt;
        &lt;/tr&gt;
        &lt;tr&gt;
          &lt;td&gt;gpt-oss-120b&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!input-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!output-token}&lt;/td&gt;
        &lt;/tr&gt;
      &lt;/table&gt;"
  ></div>
  <div
    data-pricing-endpoint="https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps"
    data-pricing-markup="&lt;h2&gt;Flex tier pricing&lt;/h2&gt;
      &lt;table&gt;
        &lt;tr&gt;
          &lt;th&gt;OpenAI models&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens&lt;/th&gt;
          &lt;th&gt;Price per 1M output tokens&lt;/th&gt;
        &lt;/tr&gt;
        &lt;tr&gt;
          &lt;td&gt;gpt-oss-120b&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!flex-input-token}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!flex-output-token}&lt;/td&gt;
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

AWS_TIER_PRICING_JSON = """
{
  "manifest": {"currencyCode": "USD"},
  "sets": {},
  "regions": {
    "US East (N. Virginia)": {
      "input-token": {"price": "0.3000000000"},
      "output-token": {"price": "1.2000000000"},
      "flex-input-token": {"price": "0.1500000000"},
      "flex-output-token": {"price": "0.6000000000"}
    }
  }
}
"""

AWS_META_COMPONENT_HTML = """
<html><body>
  <div
    data-pricing-endpoint="https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps"
    data-pricing-markup="&lt;h2&gt;Meta on-demand pricing&lt;/h2&gt;
      &lt;table&gt;
        &lt;tr&gt;
          &lt;th&gt;Meta models&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens&lt;/th&gt;
          &lt;th&gt;Price per 1M output tokens&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens (batch)&lt;/th&gt;
          &lt;th&gt;Price per 1M output tokens (batch)&lt;/th&gt;
        &lt;/tr&gt;
        &lt;tr&gt;
          &lt;td&gt;Llama 4 Maverick 17B&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrock/bedrock!meta-input!*!1000}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrock/bedrock!meta-output!*!1000!opt}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrock/bedrock!meta-batch-input!*!1000!opt}&lt;/td&gt;
          &lt;td&gt;{priceOf!bedrock/bedrock!meta-batch-output!*!1000!opt}&lt;/td&gt;
        &lt;/tr&gt;
      &lt;/table&gt;"
  ></div>
</body></html>
"""

AWS_META_PRICING_JSON = """
{
  "manifest": {"currencyCode": "USD"},
  "sets": {},
  "regions": {
    "US East (N. Virginia)": {
      "meta-input": {"price": "0.0002400000"},
      "meta-output": {"price": "0.0009700000"},
      "meta-batch-input": {"price": "0.0001200000"},
      "meta-batch-output": {"price": "0.0004850000"}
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
    assert standard.bill_condition == "全球跨区域推理"
    assert standard.input_token_price == 3.0
    assert standard.output_token_price == 15.0
    assert standard.cache_creation_5m_price == 3.75
    assert standard.cache_creation_1h_price == 6.0
    assert standard.cache_read_price == 0.3
    assert batch.input_token_price == 1.5
    assert batch.output_token_price == 7.5


def test_anthropic_aws_bedrock_moves_model_status_and_promotion_to_condition(
    monkeypatch,
) -> None:
    html = """
<html><body>
  <p>
    *IMPORTANT: Claude Sonnet 5 promotional launch pricing of $2/$10 per million
    input/output tokens is in effect through August 31, 2026, after which the
    standard pricing of $3/$15 per million input/output tokens will take effect.
  </p>
  <div
    data-pricing-endpoint="https://example.com/pricing"
    data-pricing-markup="&lt;h2&gt;Global Cross-region Inference&lt;/h2&gt;
      &lt;table&gt;
        &lt;tr&gt;
          &lt;th&gt;Anthropic models&lt;/th&gt;
          &lt;th&gt;Price per 1M input tokens&lt;/th&gt;
          &lt;th&gt;Price per 1M output tokens&lt;/th&gt;
        &lt;/tr&gt;
        &lt;tr&gt;
          &lt;td&gt;Claude Sonnet 5*&lt;/td&gt;
          &lt;td&gt;$2&lt;/td&gt;&lt;td&gt;$10&lt;/td&gt;
        &lt;/tr&gt;
      &lt;/table&gt;"
  ></div>
  <table>
    <tr>
      <th>Provider</th><th>Model Name</th><th>Regions</th>
      <th>Price per 1M input tokens</th><th>Price per 1M output tokens</th>
    </tr>
    <tr>
      <td>Anthropic</td>
      <td>Claude 3.5 Sonnet (Public Extended Access, Effective 1 Dec 2025)</td>
      <td>US East</td><td>$6</td><td>$30</td>
    </tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.aws_bedrock.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = AnthropicAwsBedrockCollector().collect(_source("Anthropic"), _context())

    assert not any(
        "*" in record.model_name or "Public Extended" in record.model_name
        for record in records
    )
    sonnet = [record for record in records if record.model_name == "Claude Sonnet 5"]
    assert len(sonnet) == 2
    by_condition = {record.bill_condition: record for record in sonnet}
    current = by_condition["全球跨区域推理; 截至2026-08-31"]
    future = by_condition["全球跨区域推理; 自2026-09-01起"]
    assert (current.input_token_price, current.output_token_price) == (2.0, 10.0)
    assert (future.input_token_price, future.output_token_price) == (3.0, 15.0)
    assert future.effective_date == "2026-09-01"
    extended = next(record for record in records if record.model_name == "Claude 3.5 Sonnet")
    assert extended.bill_condition == "regions: US East; 公开扩展访问; 自2025-12-01起"
    assert extended.effective_date == "2025-12-01"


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


def test_openai_aws_bedrock_collector_uses_nearby_region_text_as_condition(
    monkeypatch,
) -> None:
    html = """
<html><body>
  <div><p><b>Geo and In-region on-demand inference</b></p></div>
  <div><p><b>Regions: US East (N. Virginia) and US East (Ohio)</b></p></div>
  <div>
    <table>
      <tr>
        <th>OpenAI models</th>
        <th>Price per 1M input tokens</th>
        <th>Price per 1M output tokens</th>
      </tr>
      <tr><td>GPT-5.4</td><td>$2.75</td><td>$16.50</td></tr>
    </table>
  </div>
  <div><p><b>Region: AWS GovCloud (US-West)</b></p></div>
  <div>
    <table>
      <tr>
        <th>OpenAI models</th>
        <th>Price per 1M input tokens</th>
        <th>Price per 1M output tokens</th>
      </tr>
      <tr><td>GPT-5.4</td><td>$3.30</td><td>$19.80</td></tr>
    </table>
  </div>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.aws_bedrock.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = OpenAIAwsBedrockCollector().collect(_source("OpenAI"), _context())

    assert len(records) == 2
    assert {record.bill_condition for record in records} == {
        "Geo和区域内按需推理; 区域: US East (N. Virginia) and US East (Ohio)",
        "区域: AWS GovCloud (US-West)",
    }


def test_openai_aws_bedrock_collector_maps_tier_headings_to_traffic_type(
    monkeypatch,
) -> None:
    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        if url.endswith("/bedrockfoundationmodels/USD/current/bedrockfoundationmodels.json"):
            return AWS_TIER_PRICING_JSON
        return AWS_TIER_COMPONENT_HTML

    monkeypatch.setattr("llm_pricing.collectors.aws_bedrock.fetch_text", fake_fetch_text)

    records = OpenAIAwsBedrockCollector().collect(_source("OpenAI"), _context())

    by_traffic = {record.traffic_type: record for record in records}
    assert set(by_traffic) == {"priority", "flex"}
    assert by_traffic["priority"].bill_condition == "default"
    assert by_traffic["priority"].input_token_price == 0.3
    assert by_traffic["priority"].output_token_price == 1.2
    assert by_traffic["flex"].bill_condition == "default"
    assert by_traffic["flex"].input_token_price == 0.15
    assert by_traffic["flex"].output_token_price == 0.6
    assert by_traffic["flex"].model_type == "编码推理"


def test_deepseek_aws_bedrock_collector_parses_deepseek_models(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.aws_bedrock.fetch_text",
        lambda url, timeout_seconds: AWS_HTML,
    )
    records = DeepSeekAwsBedrockCollector().collect(_source("DeepSeek"), _context())

    assert len(records) == 1
    assert records[0].model_name == "DeepSeek v3.2"
    assert records[0].model_type == "编码推理"
    assert records[0].input_token_price == 0.62
    assert records[0].output_token_price == 1.85


def test_aws_bedrock_collector_ignores_price_placeholders_without_lookup(
    monkeypatch,
) -> None:
    html = """
<html><body>
  <table>
    <tr>
      <th>OpenAI models</th>
      <th>Price per 1M input tokens</th>
      <th>Price per 1M output tokens</th>
    </tr>
    <tr>
      <td>gpt-oss-120b</td>
      <td>{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!input-token}</td>
      <td>{priceOf!bedrockfoundationmodels/bedrockfoundationmodels!output-token}</td>
    </tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.aws_bedrock.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = OpenAIAwsBedrockCollector().collect(_source("OpenAI"), _context())

    assert records == []


def test_meta_aws_bedrock_collector_parses_multiplier_price_tokens(
    monkeypatch,
) -> None:
    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        if url.endswith("/bedrock/USD/current/bedrock.json"):
            return AWS_META_PRICING_JSON
        return AWS_META_COMPONENT_HTML

    monkeypatch.setattr("llm_pricing.collectors.aws_bedrock.fetch_text", fake_fetch_text)

    records = MetaAwsBedrockCollector().collect(_source("Meta"), _context())

    by_traffic = {record.traffic_type: record for record in records}
    assert set(by_traffic) == {"standard", "batch"}
    assert by_traffic["standard"].model_name == "Llama 4 Maverick 17B"
    assert by_traffic["standard"].model_type == "多模态"
    assert by_traffic["standard"].input_token_price == pytest.approx(0.24)
    assert by_traffic["standard"].output_token_price == pytest.approx(0.97)
    assert by_traffic["batch"].input_token_price == pytest.approx(0.12)
    assert by_traffic["batch"].output_token_price == pytest.approx(0.485)


def test_aws_bedrock_provider_model_types_follow_model_capabilities() -> None:
    assert _provider_model_type("Anthropic", "Claude Instant") == "生文"
    assert _provider_model_type("Anthropic", "Claude 2.1") == "生文"
    assert _provider_model_type("Anthropic", "Claude 3 Haiku") == "多模态"
    assert _provider_model_type("Meta", "Llama 3.1 Instruct (70B)") == "生文"
    assert _provider_model_type("Meta", "Llama 3.2 Instruct (1B)") == "生文"
    assert _provider_model_type("Meta", "Llama 3.2 Instruct (11B)") == "多模态"
    assert _provider_model_type("Meta", "Llama 3.2 Instruct (90B)") == "多模态"
    assert _provider_model_type("Meta", "Llama 4 Scout 17B") == "多模态"
    assert _provider_model_type("OpenAI", "gpt-oss-120b") == "编码推理"
    assert _provider_model_type("OpenAI", "GPT OSS Safeguard 120B") == "生文"


def test_aws_bedrock_human_condition_drops_embedded_default_marker() -> None:
    assert (
        _human_condition("On-Demand pricing; default; Regions: US East")
        == "按需计费; 区域: US East"
    )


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
