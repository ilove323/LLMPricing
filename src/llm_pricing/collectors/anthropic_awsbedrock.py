from __future__ import annotations

from llm_pricing.collectors.aws_bedrock import collect_provider
from llm_pricing.models import ChannelSource, PriceRecord, RunContext


class AnthropicAwsBedrockCollector:
    name = "anthropic_awsbedrock"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        return collect_provider(source, context, "Anthropic")
