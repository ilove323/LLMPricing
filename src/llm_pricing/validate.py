from __future__ import annotations

import math
import re
from datetime import datetime
from urllib.parse import urlparse

from llm_pricing.models import (
    BILL_TYPE_PRICE_FIELDS,
    BILL_TYPES,
    CURRENCIES,
    MODEL_TYPES,
    PRICE_IDENTITY_FIELDS,
    PRICE_VALUE_FIELDS,
    TRAFFIC_TYPES,
    PriceRecord,
)

REQUIRED_FIELDS = [
    "vendor_name",
    "channel_name",
    "model_name",
    "model_type",
    "bill_type",
    "bill_condition",
    "traffic_type",
    "currency",
    "website_url",
    "effective_date",
    "update_time",
    "is_history",
]


def validate_records(records: list[PriceRecord]) -> list[PriceRecord]:
    for index, record in enumerate(records, start=1):
        _validate_required_fields(record, index)
        _validate_enums(record, index)
        _validate_formats(record, index)
        _validate_price_fields(record, index)
    _validate_unique_active_price_identities(records)
    return records


def _validate_required_fields(record: PriceRecord, index: int) -> None:
    for field_name in REQUIRED_FIELDS:
        value = getattr(record, field_name)
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"record {index} missing required field: {field_name}")


def _validate_enums(record: PriceRecord, index: int) -> None:
    if record.bill_type not in BILL_TYPES:
        raise ValueError(f"record {index} invalid bill_type: {record.bill_type}")
    if record.model_type not in MODEL_TYPES:
        raise ValueError(f"record {index} invalid model_type: {record.model_type}")
    if record.traffic_type not in TRAFFIC_TYPES:
        raise ValueError(f"record {index} invalid traffic_type: {record.traffic_type}")
    if record.currency not in CURRENCIES:
        raise ValueError(f"record {index} invalid currency: {record.currency}")
    if record.is_history not in {0, 1}:
        raise ValueError(f"record {index} invalid is_history: {record.is_history}")


def _validate_formats(record: PriceRecord, index: int) -> None:
    if re.fullmatch(r"[a-z][a-z0-9_]*", record.channel_name) is None:
        raise ValueError(f"record {index} invalid channel_name: {record.channel_name}")
    parsed_url = urlparse(record.website_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError(f"record {index} invalid website_url: {record.website_url}")
    _validate_datetime_format(record.effective_date, "%Y-%m-%d", "effective_date", index)
    _validate_datetime_format(
        record.update_time,
        "%Y-%m-%d %H:%M:%S",
        "update_time",
        index,
    )


def _validate_datetime_format(value: str, pattern: str, field_name: str, index: int) -> None:
    try:
        parsed = datetime.strptime(value, pattern)
    except ValueError as exc:
        raise ValueError(f"record {index} invalid {field_name}: {value}") from exc
    if parsed.strftime(pattern) != value:
        raise ValueError(f"record {index} invalid {field_name}: {value}")


def _validate_price_fields(record: PriceRecord, index: int) -> None:
    allowed_fields = BILL_TYPE_PRICE_FIELDS[record.bill_type]
    populated_fields: list[str] = []
    for field_name in PRICE_VALUE_FIELDS:
        value = getattr(record, field_name)
        if value is None:
            continue
        populated_fields.append(field_name)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"record {index} invalid {field_name}: {value}")

    applicable_fields = [field for field in populated_fields if field in allowed_fields]
    if not applicable_fields:
        expected = ", ".join(allowed_fields)
        raise ValueError(f"record {index} bill_type requires one of: {expected}")

    unexpected_fields = [field for field in populated_fields if field not in allowed_fields]
    if unexpected_fields:
        unexpected = ", ".join(unexpected_fields)
        raise ValueError(f"record {index} unexpected price fields: {unexpected}")


def _validate_unique_active_price_identities(records: list[PriceRecord]) -> None:
    active_seen: set[tuple[object, ...]] = set()
    historical_seen: set[tuple[object, ...]] = set()
    for index, record in enumerate(records, start=1):
        identity = tuple(getattr(record, field_name) for field_name in PRICE_IDENTITY_FIELDS)
        signature = tuple(getattr(record, field_name) for field_name in PRICE_VALUE_FIELDS)
        if record.is_history == 0:
            if identity in active_seen:
                raise ValueError(
                    f"record {index} duplicate active price identity "
                    "(duplicate price identity)"
                )
            active_seen.add(identity)
            continue
        historical_key = (*identity, record.effective_date, *signature)
        if historical_key in historical_seen:
            raise ValueError(f"record {index} duplicate historical price version")
        historical_seen.add(historical_key)
