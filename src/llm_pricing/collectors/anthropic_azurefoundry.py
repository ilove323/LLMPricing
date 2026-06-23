from __future__ import annotations

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.models import ChannelSource, PriceRecord, RunContext


class AnthropicAzureFoundryCollector:
    name = "anthropic_azurefoundry"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        return AnthropicAnthropicCollector().collect(source, context)
