from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from llm_pricing.export.excel import (
    _display_length,
    export_excel,
    family_sheet_name,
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


def test_export_excel_writes_family_sheets_with_full_wide_columns(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("Google", "google", "gemini-2.5-pro", 2),
        make_record("Google", "vertexai", "gemini-2.5-pro", 3),
        make_record("Anthropic", "anthropic", "claude-sonnet-4", 3),
    ]

    export_excel(records, output_path)

    workbook = load_workbook(output_path)
    assert workbook.sheetnames[:3] == ["数据POC方案", "核心字段", "样本示例"]
    assert "全量数据" in workbook.sheetnames
    sample_sheet = workbook["样本示例"]
    sample_models = {
        sample_sheet.cell(row=row_index, column=3).value
        for row_index in range(4, sample_sheet.max_row + 1)
    }
    assert sample_models == {"gemini-2.5-pro"}
    full_sheet = workbook["全量数据"]
    assert full_sheet.max_row - 3 == len(records)
    poc_sheet = workbook["数据POC方案"]
    poc_values = [
        poc_sheet.cell(row=row_index, column=column_index).value
        for row_index in range(1, poc_sheet.max_row + 1)
        for column_index in range(1, poc_sheet.max_column + 1)
    ]
    assert any(
        isinstance(value, str) and value.startswith("重要提醒：以上统计值均为承诺项")
        for value in poc_values
    )
    workbook_values = [
        cell.value
        for worksheet in workbook.worksheets
        for row in worksheet.iter_rows()
        for cell in row
        if cell.value is not None
    ]
    assert all(
        obsolete_name not in str(value).lower()
        for value in workbook_values
        for obsolete_name in ("aistudio", "aistdio")
    )
    assert "gemini系列" in workbook.sheetnames
    assert "claude系列" in workbook.sheetnames
    sheet = workbook["gemini系列"]
    expected_columns = PRICE_COLUMNS
    header = [
        sheet.cell(row=2, column=index).value
        for index in range(1, len(expected_columns) + 1)
    ]
    assert header == expected_columns
    description_row = [
        sheet.cell(row=3, column=index).value
        for index in range(1, len(expected_columns) + 1)
    ]
    assert description_row == [FIELD_DESCRIPTIONS[column] for column in expected_columns]
    assert "分钟或小时" in FIELD_DESCRIPTIONS["audio_duration_price"]
    expected_description_lines = len(FIELD_DESCRIPTIONS["bill_type"].splitlines())
    assert sheet.row_dimensions[3].height >= expected_description_lines * 15
    for column_index, column_name in enumerate(expected_columns, start=1):
        letter = get_column_letter(column_index)
        assert sheet.column_dimensions[letter].width >= _display_length(column_name) + 2
    assert all(len(workbook[name].merged_cells.ranges) == 0 for name in workbook.sheetnames)
    vendor_column = expected_columns.index("vendor_name") + 1
    channel_column = expected_columns.index("channel_name") + 1
    image_price_column = expected_columns.index("image_gen_price") + 1
    for row_index in range(4, sheet.max_row + 1):
        assert sheet.cell(row=row_index, column=vendor_column).value
        assert sheet.cell(row=row_index, column=channel_column).value
        assert sheet.cell(row=row_index, column=image_price_column).value is None
    assert sheet.freeze_panes == "A4"
    last_column = get_column_letter(len(expected_columns))
    assert sheet.auto_filter.ref == f"A2:{last_column}{sheet.max_row}"


def test_export_excel_poc_statistics_follow_sample_semantics(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("Google", "google", "gemini-2.5-pro", 2).model_copy(
            update={"effective_date": "2026-07-01"}
        ),
        make_record("Google", "vertexai", "gemini-2.5-pro", 3).model_copy(
            update={"effective_date": "2026-07-02"}
        ),
        make_record(
            "Google",
            "google",
            "imagen-4",
            0.04,
            bill_type="按图片生成数量(张)",
        ).model_copy(
            update={
                "model_type": "生图",
                "image_gen_price": 0.04,
                "video_duration_price": None,
                "effective_date": "2026-05-01",
            }
        ),
    ]

    export_excel(records, output_path)

    sheet = load_workbook(output_path)["数据POC方案"]
    values_by_metric = {
        sheet.cell(row=row_index, column=1).value: sheet.cell(row=row_index, column=2).value
        for row_index in range(3, sheet.max_row + 1)
    }
    assert values_by_metric["最近1个月新采集模型数"] == 1
    assert values_by_metric["核心字段非空率"] == "100.00%"
    assert values_by_metric["种子抽样"] is None
    sample_sheet = load_workbook(output_path)["样本示例"]
    assert sample_sheet.max_row - 3 == 2
    assert len(sheet.merged_cells.ranges) == 0
    assert sheet.cell(row=10, column=1).value.startswith("重要提醒：以上统计值均为承诺项")


def test_export_excel_groups_different_bill_types_in_same_family_wide_sheet(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("OpenAI", "openai", "gpt-4.1", 2),
        make_record("OpenAI", "openai", "sora-2", 0.1, bill_type="按视频生成时长(秒)"),
    ]

    export_excel(records, output_path)

    workbook = load_workbook(output_path)
    assert "GPT系列" in workbook.sheetnames
    assert "sora系列" in workbook.sheetnames
    gpt_sheet = workbook["GPT系列"]
    sora_sheet = workbook["sora系列"]
    assert gpt_sheet.cell(row=4, column=3).value == "gpt-4.1"
    assert sora_sheet.cell(row=4, column=3).value == "sora-2"


def test_export_excel_keeps_all_price_columns_for_every_family_sheet(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    records = [
        make_record("OpenAI", "openai", "gpt-4.1", 2),
        make_record("OpenAI", "openai", "sora-2", 0.1, bill_type="按视频生成时长(秒)"),
    ]

    export_excel(records, output_path)

    workbook = load_workbook(output_path)
    gpt_headers = [cell.value for cell in workbook["GPT系列"][2]]
    sora_headers = [cell.value for cell in workbook["sora系列"][2]]
    assert gpt_headers == PRICE_COLUMNS
    assert sora_headers == PRICE_COLUMNS
    assert "bill_type" in gpt_headers
    assert "input_token_price" in sora_headers
    assert "output_token_price" in sora_headers
    assert "video_duration_price" in gpt_headers


def test_export_excel_fits_columns_and_wraps_long_values(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    long_url = "https://example.com/pricing/" + "very-long-path-segment/" * 5
    record = make_record("OpenAI", "openai", "gpt-4.1", 2).model_copy(
        update={"website_url": long_url}
    )

    export_excel([record], output_path)

    sheet = load_workbook(output_path)["GPT系列"]
    headers = [cell.value for cell in sheet[2]]
    model_column = headers.index("model_name") + 1
    website_column = headers.index("website_url") + 1
    model_letter = get_column_letter(model_column)
    website_letter = get_column_letter(website_column)
    assert sheet.column_dimensions[model_letter].width >= len("模型名称") + 2
    assert sheet.column_dimensions[website_letter].width >= 60
    assert sheet.cell(row=4, column=website_column).alignment.wrap_text is True


def test_export_excel_uses_east_asian_display_width(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    model_name = "一二三四五六七八九十"
    record = make_record("Kling", "kling", model_name, 2)

    export_excel([record], output_path)

    sheet = load_workbook(output_path)["kling系列"]
    headers = [cell.value for cell in sheet[2]]
    model_column = headers.index("model_name") + 1
    model_letter = get_column_letter(model_column)
    assert _display_length(model_name) == 20
    assert sheet.column_dimensions[model_letter].width >= 22


def test_export_excel_poc_statistics_exclude_history_rows(tmp_path: Path) -> None:
    output_path = tmp_path / "pricing.xlsx"
    current = make_record("Google", "google", "gemini-current", 2)
    historical = make_record("OpenAI", "openai", "gpt-retired", 2).model_copy(
        update={"is_history": 1}
    )

    export_excel([current, historical], output_path)

    sheet = load_workbook(output_path)["数据POC方案"]
    values_by_metric = {
        sheet.cell(row=row_index, column=1).value: sheet.cell(row=row_index, column=2).value
        for row_index in range(3, sheet.max_row + 1)
    }
    assert values_by_metric["覆盖模型数"] == 1
    assert values_by_metric["覆盖厂商数"] == 1
    assert values_by_metric["覆盖渠道数"] == 1
    assert values_by_metric["种子抽样"] is None


def test_merge_history_records_marks_changed_previous_row_as_history() -> None:
    previous = [make_record("OpenAI", "openai", "gpt-4.1", 2)]
    current = [make_record("OpenAI", "openai", "gpt-4.1", 3)]

    merged = merge_history_records(current, previous)

    assert len(merged) == 2
    history = next(record for record in merged if record.is_history == 1)
    active = next(record for record in merged if record.is_history == 0)
    assert history.input_token_price == 2
    assert active.input_token_price == 3


def test_merge_history_records_preserves_effective_date_for_unchanged_price() -> None:
    previous = [
        make_record("OpenAI", "openai", "gpt-4.1", 2).model_copy(
            update={"effective_date": "2026-06-01"}
        )
    ]
    current = [
        make_record("OpenAI", "openai", "gpt-4.1", 2).model_copy(
            update={"effective_date": "2026-07-08"}
        )
    ]

    merged = merge_history_records(current, previous)

    assert len(merged) == 1
    assert merged[0].is_history == 0
    assert merged[0].effective_date == "2026-06-01"


def test_merge_history_records_preserves_all_older_versions_after_repeated_changes() -> None:
    oldest = make_record("OpenAI", "openai", "gpt-4.1", 1).model_copy(
        update={"effective_date": "2026-05-01", "is_history": 1}
    )
    previous_active = make_record("OpenAI", "openai", "gpt-4.1", 2).model_copy(
        update={"effective_date": "2026-06-01"}
    )
    current = make_record("OpenAI", "openai", "gpt-4.1", 3).model_copy(
        update={"effective_date": "2026-07-01"}
    )

    merged = merge_history_records([current], [oldest, previous_active])

    assert [(record.input_token_price, record.is_history) for record in merged] == [
        (1, 1),
        (2, 1),
        (3, 0),
    ]


def test_family_sheet_name_uses_model_family_rules() -> None:
    assert (
        family_sheet_name(make_record("Anthropic", "anthropic", "Claude Sonnet 4.6", 3))
        == "claude系列"
    )
    assert family_sheet_name(make_record("Google", "google", "Gemini 2.5 Pro", 3)) == "gemini系列"
    assert (
        family_sheet_name(make_record("Google", "google", "Gemini 3.1 Flash TTS", 3))
        == "gemini系列"
    )
    assert family_sheet_name(make_record("Google", "google", "Veo 3", 3)) == "veo系列"
    assert family_sheet_name(make_record("Google", "google", "Imagen 4", 3)) == "imagen系列"
    assert (
        family_sheet_name(
            make_record("Google", "google", "Gemini 2.5 Flash Image (Nano Banana)", 3)
        )
        == "gemini系列"
    )
    assert family_sheet_name(make_record("Google", "google", "Lyria 3", 3)) == "lyria系列"
    assert family_sheet_name(make_record("OpenAI", "openai", "gpt-4.1", 3)) == "GPT系列"
    assert family_sheet_name(make_record("Meta", "aws", "Llama 4 Maverick 17B", 3)) == "llama系列"
    assert family_sheet_name(make_record("OpenAI", "openai", "o3", 3)) == "o系列"
    assert family_sheet_name(make_record("OpenAI", "openai", "chat-latest", 3)) == "GPT系列"
    assert (
        family_sheet_name(make_record("OpenAI", "openai", "gpt-image-1.5 Image", 3))
        == "gpt-image系列"
    )
    assert (
        family_sheet_name(make_record("OpenAI", "openai", "gpt-realtime-2 Audio", 3))
        == "GPT系列"
    )
    assert (
        family_sheet_name(make_record("OpenAI", "openai", "gpt-4o-mini-TTS", 3))
        == "GPT系列"
    )
    assert (
        family_sheet_name(make_record("OpenAI", "openai", "gpt-realtime-whisper", 3))
        == "GPT系列"
    )
    assert family_sheet_name(make_record("OpenAI", "openai", "whisper-1", 3)) == "whisper系列"
    assert (
        family_sheet_name(make_record("OpenAI", "openai", "computer-use-preview", 3))
        == "computer-use系列"
    )
    assert (
        family_sheet_name(make_record("volcengine", "volcengine", "语音合成大模型", 3))
        == "doubao系列"
    )
    assert family_sheet_name(make_record("Kling", "kling", "O1 video", 3)) == "kling系列"
    assert family_sheet_name(make_record("Mureka", "mureka", "O1 V8 V9", 3)) == "mureka系列"
    assert family_sheet_name(make_record("Mureka", "mureka", "TTS Model", 3)) == "mureka系列"
    assert (
        family_sheet_name(
            make_record("OpenAI", "openai", "sora-2", 3, bill_type="按视频生成时长(秒)")
        )
        == "sora系列"
    )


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


def test_load_excel_records_reads_poc_style_sheet_with_dates_and_enums(tmp_path: Path) -> None:
    poc_path = tmp_path / "poc.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "样本示例"
    sheet.cell(row=1, column=1, value="爬取gemini系列所有模型计费内容返回格式示例")
    for column_index, column_name in enumerate(PRICE_COLUMNS[:26], start=1):
        sheet.cell(row=2, column=column_index, value=column_name)
        sheet.cell(row=3, column=column_index, value=FIELD_DESCRIPTIONS[column_name])
    row = make_record("Google", "GCP", "gemini-3.1-pro-preview", 2).to_excel_row()
    row["bill_type"] = "按输入输出tokens（百万）"
    row["traffic_type"] = "ON_DEMAND"
    row["effective_date"] = datetime(2026, 3, 9)
    row["update_time"] = datetime(2026, 6, 18, 9, 0, 0)
    for column_index, column_name in enumerate(PRICE_COLUMNS[:26], start=1):
        sheet.cell(row=4, column=column_index, value=row[column_name])
    workbook.save(poc_path)

    loaded = load_excel_records(poc_path)

    assert len(loaded) == 1
    assert loaded[0].bill_type == "按输入输出tokens(百万)"
    assert loaded[0].traffic_type == "standard"
    assert loaded[0].effective_date == "2026-03-09"
    assert loaded[0].update_time == "2026-06-18 09:00:00"
