from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from llm_pricing.models import ChannelSource


def load_sources(path: Path) -> list[ChannelSource]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("brands"), list):
        raise ValueError("config must contain a brands list")

    sources: list[ChannelSource] = []
    for brand in raw["brands"]:
        vendor_name = _required_str(brand, "vendor_name")
        default_currency = _required_str(brand, "default_currency")
        channels = brand.get("channels")
        if not isinstance(channels, list):
            raise ValueError(f"{vendor_name}.channels must be a list")

        for channel in channels:
            enabled = bool(channel.get("enabled", True))
            if not enabled:
                continue
            channel_name = _required_str(channel, "channel_name")
            collector = _required_str(channel, "collector")
            expected_prefix = f"{_normalize_name(vendor_name)}_{_normalize_name(channel_name)}"
            if not collector.startswith(expected_prefix):
                raise ValueError(
                    "collector must start with normalized vendor and channel: "
                    f"expected prefix {expected_prefix}, got {collector}"
                )
            sources.append(
                ChannelSource(
                    vendor_name=vendor_name,
                    default_currency=_optional_str(channel, "currency", default_currency),
                    channel_name=channel_name,
                    website_url=_required_str(channel, "website_url"),
                    collector=collector,
                    enabled=enabled,
                )
            )
    return sources


def _required_str(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or value == "":
        raise ValueError(f"missing required string field: {key}")
    return value


def _optional_str(data: dict[str, Any], key: str, default: str) -> str:
    value = data.get(key, default)
    if not isinstance(value, str) or value == "":
        raise ValueError(f"invalid optional string field: {key}")
    return value


def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
