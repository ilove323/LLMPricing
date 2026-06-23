from pathlib import Path

from openpyxl import load_workbook

from llm_pricing.export.excel import export_excel, sort_records_for_excel
from llm_pricing.models import PRICE_COLUMNS, PriceRecord


def make_record(
    vendor_name: str,
    channel_name: str,
    model_name: str,
    input_token_price: float,
) -> PriceRecord:
    return PriceRecord(
        vendor_name=vendor_name,
        channel_name=channel_name,
        model_name=model_name,
        model_type="多模态",
        bill_type="按输入输出tokens(百万)",
        bill_condition="default",
        traffic_type="standard",
        input_token_price=input_token_price,
        output_token_price=input_token_price * 4,
        currency="USD",
        website_url="https://example.com/pricing",
        effective_date="2026-06-23",
        update_time="2026-06-23 09:00:00",
        is_history=0,
    )


def test_sort_records_for_excel_groups_vendor_and_channel() -> None:
    records = [
        make_record("Anthropic", "anthropic", "claude-sonnet-4", 3),
        make_record("OpenAI", "azure", "gpt-4.1", 2),
        make_record("OpenAI", "openai", "gpt-4.1-mini", 0.4),
        make_record("OpenAI", "openai", "gpt-4.1", 2),
    ]

    sorted_records = sort_records_for_excel(records)

    sorted_keys = [
        (record.vendor_name, record.channel_name, record.model_name) for record in sorted_records
    ]
    assert sorted_keys == [
        ("Anthropic", "anthropic", "claude-sonnet-4"),
        ("OpenAI", "azure", "gpt-4.1"),
        ("OpenAI", "openai", "gpt-4.1"),
        ("OpenAI", "openai", "gpt-4.1-mini"),
    ]


def test_export_excel_writes_columns_and_merges_vendor_channel(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("OpenAI", "openai", "gpt-4.1", 2),
        make_record("OpenAI", "openai", "gpt-4.1-mini", 0.4),
        make_record("OpenAI", "azure", "gpt-4.1", 2),
        make_record("Anthropic", "anthropic", "claude-sonnet-4", 3),
    ]

    export_excel(records, output_path)

    workbook = load_workbook(output_path)
    sheet = workbook["pricing"]
    header = [sheet.cell(row=1, column=index).value for index in range(1, len(PRICE_COLUMNS) + 1)]
    assert header == PRICE_COLUMNS
    assert "A3:A5" in {str(range_ref) for range_ref in sheet.merged_cells.ranges}
    assert "B4:B5" in {str(range_ref) for range_ref in sheet.merged_cells.ranges}
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == f"A1:Z{sheet.max_row}"
