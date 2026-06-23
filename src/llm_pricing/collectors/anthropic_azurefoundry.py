from __future__ import annotations

from dataclasses import replace

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.models import ChannelSource, PriceRecord, RunContext

ANTHROPIC_PRICING_URL = "https://docs.anthropic.com/en/docs/about-claude/pricing"


class AnthropicAzureFoundryCollector:
    name = "anthropic_azurefoundry"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        pricing_source = replace(source, website_url=ANTHROPIC_PRICING_URL)
        records = AnthropicAnthropicCollector().collect(pricing_source, context)
        return [
            record.model_copy(
                update={
                    "channel_name": source.channel_name,
                    "website_url": source.website_url,
                }
            )
            for record in records
        ]
