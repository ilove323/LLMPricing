from __future__ import annotations

from typing import Protocol

from llm_pricing.models import ChannelSource, PriceRecord, RunContext


class Collector(Protocol):
    name: str

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        """Collect normalized pricing records for one brand and one channel."""
