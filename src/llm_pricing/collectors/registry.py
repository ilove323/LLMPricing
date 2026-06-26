from __future__ import annotations

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.collectors.anthropic_awsbedrock import AnthropicAwsBedrockCollector
from llm_pricing.collectors.anthropic_azurefoundry import AnthropicAzureFoundryCollector
from llm_pricing.collectors.anthropic_vertexai import AnthropicVertexAICollector
from llm_pricing.collectors.base import Collector
from llm_pricing.collectors.black_forest_labs_bfl import BlackForestLabsBFLCollector
from llm_pricing.collectors.deepseek_awsbedrock import DeepSeekAwsBedrockCollector
from llm_pricing.collectors.deepseek_deepseek import DeepSeekDeepSeekCollector
from llm_pricing.collectors.glm_glm import GLMGLMCollector
from llm_pricing.collectors.google_google import GoogleGoogleCollector
from llm_pricing.collectors.google_vertexai import GoogleVertexAICollector
from llm_pricing.collectors.kimi_kimi import KimiKimiCollector
from llm_pricing.collectors.kling_kling import KlingKlingCollector
from llm_pricing.collectors.midjourney_midjourney import MidjourneyMidjourneyCollector
from llm_pricing.collectors.minimax_minimax import MiniMaxMiniMaxCollector
from llm_pricing.collectors.mureka_mureka import MurekaMurekaCollector
from llm_pricing.collectors.openai_awsbedrock import OpenAIAwsBedrockCollector
from llm_pricing.collectors.openai_azurefoundry import OpenAIAzureFoundryCollector
from llm_pricing.collectors.openai_openai import OpenAIOpenAICollector
from llm_pricing.collectors.volcengine_volcengine import VolcengineVolcengineCollector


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
        GLMGLMCollector(),
        KimiKimiCollector(),
        MiniMaxMiniMaxCollector(),
        DeepSeekDeepSeekCollector(),
        DeepSeekAwsBedrockCollector(),
        VolcengineVolcengineCollector(),
        KlingKlingCollector(),
        MurekaMurekaCollector(),
        BlackForestLabsBFLCollector(),
        MidjourneyMidjourneyCollector(),
    ]
    return CollectorRegistry({collector.name: collector for collector in collectors})
