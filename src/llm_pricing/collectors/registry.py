from __future__ import annotations

from llm_pricing.collectors.base import Collector


class CollectorRegistry:
    def __init__(self, collectors: dict[str, Collector]) -> None:
        self._collectors = collectors

    def get(self, name: str) -> Collector:
        try:
            return self._collectors[name]
        except KeyError as exc:
            raise KeyError(f"unknown collector: {name}") from exc
