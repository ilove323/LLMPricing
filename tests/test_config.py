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


def test_load_sources_rejects_collector_name_that_does_not_match_brand_channel(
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

    with pytest.raises(ValueError, match="collector must start with normalized vendor and channel"):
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
