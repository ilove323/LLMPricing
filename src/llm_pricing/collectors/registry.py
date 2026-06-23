from __future__ import annotations

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.collectors.base import Collector
from llm_pricing.collectors.google_aistudio import GoogleAistudioCollector
from llm_pricing.collectors.minimax_minimax import MiniMaxMiniMaxCollector
from llm_pricing.collectors.minimax_tokenplan import MiniMaxTokenplanCollector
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
        AnthropicAnthropicCollector(),
        GoogleAistudioCollector(),
        MiniMaxMiniMaxCollector(),
        MiniMaxTokenplanCollector(),
    ]
    return CollectorRegistry({collector.name: collector for collector in collectors})
