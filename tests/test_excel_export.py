from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from llm_pricing.export.excel import (
    columns_for_bill_type,
    export_excel,
    load_excel_records,
    merge_history_records,
    sort_records_for_excel,
)
from llm_pricing.models import FIELD_DESCRIPTIONS, PRICE_COLUMNS, PriceRecord


def make_record(
    vendor_name: str,
    channel_name: str,
    model_name: str,
    input_token_price: float,
    bill_type: str = "按输入输出tokens(百万)",
) -> PriceRecord:
    return PriceRecord(
        vendor_name=vendor_name,
        channel_name=channel_name,
        model_name=model_name,
        model_type="多模态",
        bill_type=bill_type,
        bill_condition="default",
        traffic_type="standard",
        input_token_price=input_token_price if bill_type == "按输入输出tokens(百万)" else None,
        output_token_price=input_token_price * 4 if bill_type == "按输入输出tokens(百万)" else None,
        video_duration_price=input_token_price if bill_type == "按视频生成时长(秒)" else None,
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


def test_export_excel_writes_columns_without_merging_cells(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("OpenAI", "openai", "gpt-4.1", 2),
        make_record("OpenAI", "openai", "gpt-4.1-mini", 0.4),
        make_record("OpenAI", "azure", "gpt-4.1", 2),
        make_record("Anthropic", "anthropic", "claude-sonnet-4", 3),
    ]

    export_excel(records, output_path)

    workbook = load_workbook(output_path)
    assert "summary" in workbook.sheetnames
    assert "按输入输出tokens(百万)" in workbook.sheetnames
    sheet = workbook["按输入输出tokens(百万)"]
    expected_columns = columns_for_bill_type("按输入输出tokens(百万)")
    header = [
        sheet.cell(row=1, column=index).value
        for index in range(1, len(expected_columns) + 1)
    ]
    assert header == expected_columns
    description_row = [
        sheet.cell(row=2, column=index).value
        for index in range(1, len(expected_columns) + 1)
    ]
    assert description_row == [FIELD_DESCRIPTIONS[column] for column in expected_columns]
    assert list(sheet.merged_cells.ranges) == []
    vendor_column = expected_columns.index("vendor_name") + 1
    channel_column = expected_columns.index("channel_name") + 1
    for row_index in range(3, sheet.max_row + 1):
        assert sheet.cell(row=row_index, column=vendor_column).value
        assert sheet.cell(row=row_index, column=channel_column).value
    assert sheet.freeze_panes == "A3"
    last_column = get_column_letter(len(expected_columns))
    assert sheet.auto_filter.ref == f"A1:{last_column}{sheet.max_row}"


def test_export_excel_creates_one_sheet_per_bill_type(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("OpenAI", "openai", "gpt-4.1", 2),
        make_record("OpenAI", "openai", "sora-2", 0.1, bill_type="按视频生成时长(秒)"),
    ]

    export_excel(records, output_path)

    workbook = load_workbook(output_path)
    assert workbook.sheetnames[:3] == [
        "summary",
        "按输入输出tokens(百万)",
        "按视频生成时长(秒)",
    ]
    token_sheet = workbook["按输入输出tokens(百万)"]
    video_sheet = workbook["按视频生成时长(秒)"]
    assert token_sheet.cell(row=3, column=3).value == "gpt-4.1"
    assert video_sheet.cell(row=3, column=3).value == "sora-2"


def test_export_excel_only_writes_needed_price_columns_per_bill_type(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("OpenAI", "openai", "gpt-4.1", 2),
        make_record("OpenAI", "openai", "sora-2", 0.1, bill_type="按视频生成时长(秒)"),
    ]

    export_excel(records, output_path)

    workbook = load_workbook(output_path)
    token_headers = [cell.value for cell in workbook["按输入输出tokens(百万)"][1]]
    video_headers = [cell.value for cell in workbook["按视频生成时长(秒)"][1]]
    assert "bill_type" not in token_headers
    assert "bill_type" not in video_headers
    assert "input_token_price" in token_headers
    assert "output_token_price" in token_headers
    assert "video_duration_price" not in token_headers
    assert "video_duration_price" in video_headers
    assert "input_token_price" not in video_headers
    assert "output_token_price" not in video_headers


def test_export_excel_fits_columns_and_wraps_long_values(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    long_url = "https://example.com/pricing/" + "very-long-path-segment/" * 5
    record = make_record("OpenAI", "openai", "gpt-4.1", 2).model_copy(
        update={"website_url": long_url}
    )

    export_excel([record], output_path)

    sheet = load_workbook(output_path)["按输入输出tokens(百万)"]
    headers = [cell.value for cell in sheet[1]]
    model_column = headers.index("model_name") + 1
    website_column = headers.index("website_url") + 1
    model_letter = get_column_letter(model_column)
    website_letter = get_column_letter(website_column)
    assert sheet.column_dimensions[model_letter].width >= len("模型名称") + 2
    assert sheet.column_dimensions[website_letter].width >= 60
    assert sheet.cell(row=3, column=website_column).alignment.wrap_text is True


def test_merge_history_records_marks_changed_previous_row_as_history() -> None:
    previous = [make_record("OpenAI", "openai", "gpt-4.1", 2)]
    current = [make_record("OpenAI", "openai", "gpt-4.1", 3)]

    merged = merge_history_records(current, previous)

    assert len(merged) == 2
    history = next(record for record in merged if record.is_history == 1)
    active = next(record for record in merged if record.is_history == 0)
    assert history.input_token_price == 2
    assert active.input_token_price == 3


def test_load_excel_records_reads_old_pricing_sheet_and_fills_merged_cells(tmp_path: Path) -> None:
    old_path = tmp_path / "old.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "pricing"
    for column_index, column_name in enumerate(PRICE_COLUMNS, start=1):
        sheet.cell(row=1, column=column_index, value=column_name)
    first = make_record("OpenAI", "openai", "gpt-4.1", 2).to_excel_row()
    second = make_record("OpenAI", "openai", "gpt-4.1-mini", 0.4).to_excel_row()
    for row_index, row in enumerate([first, second], start=2):
        for column_index, column_name in enumerate(PRICE_COLUMNS, start=1):
            sheet.cell(row=row_index, column=column_index, value=row[column_name])
    sheet.merge_cells("A2:A3")
    sheet.merge_cells("B2:B3")
    workbook.save(old_path)

    loaded = load_excel_records(old_path)

    assert len(loaded) == 2
    assert loaded[0].vendor_name == "OpenAI"
    assert loaded[1].vendor_name == "OpenAI"
    assert loaded[1].channel_name == "openai"
    assert loaded[1].model_name == "gpt-4.1-mini"


def test_load_excel_records_skips_description_row_from_new_export(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    export_excel(
        [
            make_record("OpenAI", "openai", "gpt-4.1", 2),
            make_record("OpenAI", "openai", "gpt-4.1-mini", 0.4),
        ],
        output_path,
    )

    loaded = load_excel_records(output_path)

    assert [record.model_name for record in loaded] == ["gpt-4.1", "gpt-4.1-mini"]
    assert [record.bill_type for record in loaded] == [
        "按输入输出tokens(百万)",
        "按输入输出tokens(百万)",
    ]
