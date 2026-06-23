from __future__ import annotations

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.collectors.anthropic_awsbedrock import AnthropicAwsBedrockCollector
from llm_pricing.collectors.anthropic_azurefoundry import AnthropicAzureFoundryCollector
from llm_pricing.collectors.anthropic_vertexai import AnthropicVertexAICollector
from llm_pricing.collectors.base import Collector
from llm_pricing.collectors.byteplus_modelark import BytePlusModelArkCollector
from llm_pricing.collectors.deepseek_awsbedrock import DeepSeekAwsBedrockCollector
from llm_pricing.collectors.deepseek_deepseek import DeepSeekDeepSeekCollector
from llm_pricing.collectors.google_google import GoogleGoogleCollector
from llm_pricing.collectors.google_vertexai import GoogleVertexAICollector
from llm_pricing.collectors.minimax_minimax import MiniMaxMiniMaxCollector
from llm_pricing.collectors.minimax_tokenplan import MiniMaxTokenplanCollector
from llm_pricing.collectors.openai_awsbedrock import OpenAIAwsBedrockCollector
from llm_pricing.collectors.openai_azurefoundry import OpenAIAzureFoundryCollector
from llm_pricing.collectors.openai_openai import OpenAIOpenAICollector


class CollectorRegistry:
    def __init__(self, collectors: dict[str, Collector]) -> None:
        self._collectors = collectors

    def get(self, name: str) -> Collector:
        try:
            return self._collectors[name]
        except KeyError as exc:
            raise KeyError(f"unknown collector: {name}") from exc


def default_registry() -> CollectorRegistry:
    collectors = [
        OpenAIOpenAICollector(),
        OpenAIAzureFoundryCollector(),
        OpenAIAwsBedrockCollector(),
        AnthropicAnthropicCollector(),
        AnthropicAzureFoundryCollector(),
        AnthropicAwsBedrockCollector(),
        AnthropicVertexAICollector(),
        GoogleGoogleCollector(),
        GoogleVertexAICollector(),
        MiniMaxMiniMaxCollector(),
        MiniMaxTokenplanCollector(),
        DeepSeekDeepSeekCollector(),
        DeepSeekAwsBedrockCollector(),
        BytePlusModelArkCollector(),
    ]
    return CollectorRegistry({collector.name: collector for collector in collectors})
