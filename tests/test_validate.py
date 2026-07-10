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

    with pytest.raises(ValueError, match="bill_type requires one of"):
        validate_records([record])


def test_validate_records_rejects_invalid_traffic_type() -> None:
    with pytest.raises(ValueError, match="traffic_type"):
        validate_records([make_record(traffic_type="vip")])


def test_validate_records_rejects_invalid_model_type() -> None:
    with pytest.raises(ValueError, match="model_type"):
        validate_records([make_record(model_type="文本")])


def test_validate_records_rejects_invalid_currency() -> None:
    with pytest.raises(ValueError, match="currency"):
        validate_records([make_record(currency="EUR")])


def test_validate_records_rejects_non_lowercase_channel_name() -> None:
    with pytest.raises(ValueError, match="channel_name"):
        validate_records([make_record(channel_name="OpenAI")])


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("website_url", "not-a-url"),
        ("effective_date", "2026/06/23"),
        ("update_time", "2026-06-23T09:00:00"),
    ],
)
def test_validate_records_rejects_invalid_format(field_name: str, value: str) -> None:
    with pytest.raises(ValueError, match=field_name):
        validate_records([make_record(**{field_name: value})])


@pytest.mark.parametrize("price", [-1.0, float("nan"), float("inf")])
def test_validate_records_rejects_invalid_price_value(price: float) -> None:
    with pytest.raises(ValueError, match="input_token_price"):
        validate_records([make_record(input_token_price=price)])


def test_validate_records_requires_price_matching_bill_type() -> None:
    record = make_record(
        bill_type="按视频生成时长(秒)",
        input_token_price=None,
        output_token_price=None,
    )

    with pytest.raises(ValueError, match="requires one of: video_duration_price"):
        validate_records([record])


def test_validate_records_rejects_price_field_from_another_bill_type() -> None:
    record = make_record(
        bill_type="按视频生成时长(秒)",
        input_token_price=None,
        output_token_price=None,
        video_duration_price=0.1,
        image_gen_price=0.2,
    )

    with pytest.raises(ValueError, match="unexpected price fields: image_gen_price"):
        validate_records([record])


@pytest.mark.parametrize("model_type", ["音乐", "向量"])
def test_validate_records_accepts_extended_model_types_not_in_word(model_type: str) -> None:
    records = validate_records([make_record(model_type=model_type)])

    assert records[0].model_type == model_type


def test_validate_records_rejects_same_active_identity_with_different_prices() -> None:
    records = [
        make_record(input_token_price=2.0, output_token_price=8.0),
        make_record(input_token_price=3.0, output_token_price=9.0),
    ]

    with pytest.raises(ValueError, match="duplicate price identity"):
        validate_records(records)


def test_validate_records_rejects_exact_duplicate_active_identity() -> None:
    record = make_record()

    with pytest.raises(ValueError, match="duplicate active price identity"):
        validate_records([record, record.model_copy()])


def test_validate_records_allows_history_and_current_price_for_same_identity() -> None:
    records = [
        make_record(input_token_price=2.0, output_token_price=8.0, is_history=1),
        make_record(input_token_price=3.0, output_token_price=9.0, is_history=0),
    ]

    assert len(validate_records(records)) == 2


def test_validate_records_allows_multiple_historical_versions_for_same_identity() -> None:
    records = [
        make_record(
            input_token_price=1.0,
            output_token_price=4.0,
            effective_date="2026-05-01",
            is_history=1,
        ),
        make_record(
            input_token_price=2.0,
            output_token_price=8.0,
            effective_date="2026-06-01",
            is_history=1,
        ),
        make_record(
            input_token_price=3.0,
            output_token_price=12.0,
            effective_date="2026-07-01",
            is_history=0,
        ),
    ]

    assert len(validate_records(records)) == 3
