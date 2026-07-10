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
  - vendor_name: volcengine
    default_currency: USD
    channels:
      - channel_name: volcengine
        website_url: https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd
        collector: volcengine_volcengine
        currency: CNY
        enabled: true
""",
        encoding="utf-8",
    )

    sources = load_sources(config_path)

    assert sources[0].default_currency == "CNY"


def test_load_sources_rejects_non_lowercase_channel_name(tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: Google
    default_currency: USD
    channels:
      - channel_name: VertexAI
        website_url: https://cloud.google.com/vertex-ai/pricing
        collector: google_vertexai
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="lowercase English"):
        load_sources(config_path)


def test_load_sources_rejects_duplicate_vendor_channel(tmp_path: Path) -> None:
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
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate vendor/channel"):
        load_sources(config_path)


def test_load_sources_rejects_currency_outside_requirement_enum(tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: EUR
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="currency must be USD or CNY"):
        load_sources(config_path)


@pytest.mark.parametrize(
    "url_field",
    [
        "website_url: pricing.example.com",
        "website_url: https://pricing.example.com\n        price_urls: [file:///tmp/a]",
    ],
)
def test_load_sources_rejects_non_http_pricing_url(
    tmp_path: Path,
    url_field: str,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        f"""
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        {url_field}
        collector: openai_openai
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="pricing URL must use http or https"):
        load_sources(config_path)


def test_registry_raises_for_unknown_collector() -> None:
    registry = CollectorRegistry({})

    with pytest.raises(KeyError, match="unknown collector"):
        registry.get("missing_collector")


def test_default_config_uses_requirement_channel_names() -> None:
    sources = load_sources(Path("configs/pricing_sources.yaml"))

    channel_names = {source.channel_name for source in sources}
    assert {"awsbedrock", "azurefoundry", "tokenplan"}.isdisjoint(channel_names)
    assert {
        "aws",
        "azure",
        "openai",
        "anthropic",
        "vertexai",
        "google",
        "minimax",
        "glm",
        "kimi",
        "kling",
        "mureka",
        "bfl",
        "midjourney",
    }.issubset(channel_names)
    assert "aistudio" not in channel_names


def test_default_config_includes_domestic_llm_official_channels() -> None:
    sources = load_sources(Path("configs/pricing_sources.yaml"))
    vendor_channels = {(source.vendor_name, source.channel_name) for source in sources}

    assert ("volcengine", "volcengine") in vendor_channels
    assert ("GLM", "glm") in vendor_channels
    assert ("Kimi", "kimi") in vendor_channels
    assert ("MiniMax", "minimax") in vendor_channels
    assert ("Kling", "kling") in vendor_channels
    assert ("Mureka", "mureka") in vendor_channels
    assert ("Black Forest Labs", "bfl") in vendor_channels
    assert ("Midjourney", "midjourney") in vendor_channels
    assert not any(source.vendor_name == "BytePlus" for source in sources)


def test_default_config_excludes_anthropic_azure_channel() -> None:
    sources = load_sources(Path("configs/pricing_sources.yaml"))
    vendor_channels = {(source.vendor_name, source.channel_name) for source in sources}

    assert ("Anthropic", "azure") not in vendor_channels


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
    assert (
        source_by_vendor_channel[("GLM", "glm")].website_url
        == "https://open.bigmodel.cn/pricing"
    )
    assert source_by_vendor_channel[("GLM", "glm")].default_currency == "CNY"
    assert (
        source_by_vendor_channel[("Kimi", "kimi")].website_url
        == "https://platform.kimi.com/docs/pricing/chat"
    )
    assert source_by_vendor_channel[("Kimi", "kimi")].default_currency == "CNY"
    assert (
        source_by_vendor_channel[("MiniMax", "minimax")].website_url
        == "https://platform.minimaxi.com/docs/guides/pricing-paygo"
    )
    assert source_by_vendor_channel[("MiniMax", "minimax")].price_urls == (
        "https://platform.minimaxi.com/subscribe/token-plan?tab=api-enterprise",
    )
    assert source_by_vendor_channel[("MiniMax", "minimax")].default_currency == "CNY"
    assert (
        source_by_vendor_channel[("DeepSeek", "deepseek")].website_url
        == "https://api-docs.deepseek.com/zh-cn/quick_start/pricing"
    )
    assert source_by_vendor_channel[("DeepSeek", "deepseek")].default_currency == "CNY"
    assert (
        source_by_vendor_channel[("volcengine", "volcengine")].website_url
        == "https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd"
    )
    assert source_by_vendor_channel[("volcengine", "volcengine")].default_currency == "CNY"
    assert (
        source_by_vendor_channel[("Kling", "kling")].website_url
        == "https://kling.ai/dev/pricing"
    )
    assert source_by_vendor_channel[("Kling", "kling")].default_currency == "CNY"
    assert (
        source_by_vendor_channel[("Mureka", "mureka")].website_url
        == "https://platform.mureka.ai/pricing"
    )
    assert (
        source_by_vendor_channel[("Black Forest Labs", "bfl")].website_url
        == "https://bfl.ai/pricing"
    )
    assert (
        source_by_vendor_channel[("Midjourney", "midjourney")].website_url
        == "https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans"
    )
