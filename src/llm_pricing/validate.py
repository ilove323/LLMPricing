from __future__ import annotations

from llm_pricing.models import (
    BILL_TYPES,
    MODEL_TYPES,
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
        _validate_price_fields(record, index)
    return records


def _validate_required_fields(record: PriceRecord, index: int) -> None:
    for field_name in REQUIRED_FIELDS:
        value = getattr(record, field_name)
        if value is None or value == "":
            raise ValueError(f"record {index} missing required field: {field_name}")


def _validate_enums(record: PriceRecord, index: int) -> None:
    if record.bill_type not in BILL_TYPES:
        raise ValueError(f"record {index} invalid bill_type: {record.bill_type}")
    if record.model_type not in MODEL_TYPES:
        raise ValueError(f"record {index} invalid model_type: {record.model_type}")
    if record.traffic_type not in TRAFFIC_TYPES:
        raise ValueError(f"record {index} invalid traffic_type: {record.traffic_type}")
    if record.is_history not in {0, 1}:
        raise ValueError(f"record {index} invalid is_history: {record.is_history}")


def _validate_price_fields(record: PriceRecord, index: int) -> None:
    has_price = any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
    if not has_price:
        raise ValueError(f"record {index} must have at least one price field")
