from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from llm_pricing.models import CURRENCIES, ChannelSource


def load_sources(path: Path) -> list[ChannelSource]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("brands"), list):
        raise ValueError("config must contain a brands list")

    sources: list[ChannelSource] = []
    source_keys: set[tuple[str, str]] = set()
    for brand in raw["brands"]:
        vendor_name = _required_str(brand, "vendor_name")
        default_currency = _validate_currency(_required_str(brand, "default_currency"))
        channels = brand.get("channels")
        if not isinstance(channels, list):
            raise ValueError(f"{vendor_name}.channels must be a list")

        for channel in channels:
            enabled = bool(channel.get("enabled", True))
            if not enabled:
                continue
            channel_name = _required_str(channel, "channel_name")
            if re.fullmatch(r"[a-z][a-z0-9_]*", channel_name) is None:
                raise ValueError(
                    f"channel_name must use lowercase English: {channel_name}"
                )
            source_key = (vendor_name, channel_name)
            if source_key in source_keys:
                raise ValueError(f"duplicate vendor/channel: {vendor_name}/{channel_name}")
            source_keys.add(source_key)
            collector = _required_str(channel, "collector")
            expected_prefix = f"{_normalize_name(vendor_name)}_"
            if not collector.startswith(expected_prefix):
                raise ValueError(
                    "collector must start with normalized vendor: "
                    f"expected prefix {expected_prefix}, got {collector}"
                )
            currency = _validate_currency(
                _optional_str(channel, "currency", default_currency)
            )
            website_url = _validate_pricing_url(
                _required_str(channel, "website_url")
            )
            price_urls = tuple(
                _validate_pricing_url(url)
                for url in _optional_str_list(channel, "price_urls")
            )
            sources.append(
                ChannelSource(
                    vendor_name=vendor_name,
                    default_currency=currency,
                    channel_name=channel_name,
                    website_url=website_url,
                    collector=collector,
                    enabled=enabled,
                    price_urls=price_urls,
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


def _optional_str_list(data: dict[str, Any], key: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"invalid optional list field: {key}")
    if not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"invalid optional string list field: {key}")
    return tuple(value)


def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _validate_currency(value: str) -> str:
    if value not in CURRENCIES:
        raise ValueError(f"currency must be USD or CNY: {value}")
    return value


def _validate_pricing_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"pricing URL must use http or https: {value}")
    return value
