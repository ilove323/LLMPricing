from pathlib import Path

import pytest

from llm_pricing.collectors.registry import CollectorRegistry
from llm_pricing.config import load_sources


def test_load_sources_flattens_enabled_brand_channels(tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
      - channel_name: azure
        website_url: https://azure.microsoft.com/pricing/details/cognitive-services/openai-service/
        collector: openai_azure
        enabled: false
""",
        encoding="utf-8",
    )

    sources = load_sources(config_path)

    assert len(sources) == 1
    assert sources[0].vendor_name == "OpenAI"
    assert sources[0].channel_name == "openai"
    assert sources[0].collector == "openai_openai"


def test_load_sources_allows_channel_name_to_differ_from_collector_suffix(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: aws
        website_url: https://aws.amazon.com/bedrock/pricing/
        collector: openai_awsbedrock
        enabled: true
""",
        encoding="utf-8",
    )

    sources = load_sources(config_path)

    assert sources[0].channel_name == "aws"
    assert sources[0].collector == "openai_awsbedrock"


def test_load_sources_allows_multiple_collectors_for_same_display_channel(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: MiniMax
    default_currency: USD
    channels:
      - channel_name: minimax
        website_url: https://platform.minimax.io/docs/guides/pricing-token-plan
        collector: minimax_tokenplan
        enabled: true
""",
        encoding="utf-8",
    )

    sources = load_sources(config_path)

    assert sources[0].channel_name == "minimax"
    assert sources[0].collector == "minimax_tokenplan"


def test_load_sources_rejects_collector_name_that_does_not_match_vendor(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: anthropic_anthropic
        enabled: true
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="collector must start with normalized vendor"):
        load_sources(config_path)


def test_load_sources_allows_channel_currency_override(tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: BytePlus
    default_currency: USD
    channels:
      - channel_name: modelark
        website_url: https://www.volcengine.com/docs/82379/1099320
        collector: byteplus_modelark
        currency: CNY
        enabled: true
""",
        encoding="utf-8",
    )

    sources = load_sources(config_path)

    assert sources[0].default_currency == "CNY"


def test_registry_raises_for_unknown_collector() -> None:
    registry = CollectorRegistry({})

    with pytest.raises(KeyError, match="unknown collector"):
        registry.get("missing_collector")


def test_default_config_uses_requirement_channel_names() -> None:
    sources = load_sources(Path("configs/pricing_sources.yaml"))

    channel_names = {source.channel_name for source in sources}
    assert {"awsbedrock", "azurefoundry", "tokenplan"}.isdisjoint(channel_names)
    assert {"aws", "azure", "openai", "anthropic", "vertexai", "google", "minimax"}.issubset(
        channel_names
    )
    assert "aistudio" not in channel_names


def test_default_config_uses_user_confirmed_pricing_urls() -> None:
    sources = load_sources(Path("configs/pricing_sources.yaml"))
    source_by_vendor_channel = {
        (source.vendor_name, source.channel_name): source for source in sources
    }

    assert (
        source_by_vendor_channel[("OpenAI", "azure")].website_url
        == "https://azure.microsoft.com/en-us/pricing/details/azure-openai/"
    )
    assert (
        source_by_vendor_channel[("Anthropic", "vertexai")].website_url
        == "https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn#claude-models"
    )
    assert (
        source_by_vendor_channel[("Google", "vertexai")].website_url
        == "https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn"
    )
    assert (
        source_by_vendor_channel[("Google", "google")].website_url
        == "https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn"
    )
