from datetime import datetime

import pytest

from llm_pricing.models import PriceRecord
from llm_pricing.validate import validate_records


def make_record(**overrides: object) -> PriceRecord:
    base = PriceRecord(
        vendor_name="OpenAI",
        channel_name="openai",
        model_name="gpt-4.1",
        model_type="多模态",
        bill_type="按输入输出tokens(百万)",
        bill_condition="default",
        traffic_type="standard",
        input_token_price=2.0,
        output_token_price=8.0,
        currency="USD",
        website_url="https://platform.openai.com/docs/pricing",
        effective_date="2026-06-23",
        update_time=datetime(2026, 6, 23, 9, 0, 0).strftime("%Y-%m-%d %H:%M:%S"),
        is_history=0,
    )
    return base.model_copy(update=overrides)


def test_validate_records_accepts_valid_record() -> None:
    records = validate_records([make_record()])

    assert records[0].model_name == "gpt-4.1"


def test_validate_records_rejects_missing_required_field() -> None:
    with pytest.raises(ValueError, match="model_name"):
        validate_records([make_record(model_name="")])


def test_validate_records_rejects_record_without_any_price() -> None:
    record = make_record(input_token_price=None, output_token_price=None)

    with pytest.raises(ValueError, match="at least one price field"):
        validate_records([record])


def test_validate_records_rejects_invalid_traffic_type() -> None:
    with pytest.raises(ValueError, match="traffic_type"):
        validate_records([make_record(traffic_type="vip")])


def test_validate_records_rejects_invalid_model_type() -> None:
    with pytest.raises(ValueError, match="model_type"):
        validate_records([make_record(model_type="文本")])


def test_validate_records_accepts_extended_model_types_not_in_word() -> None:
    records = validate_records([make_record(model_type="音乐")])

    assert records[0].model_type == "音乐"
