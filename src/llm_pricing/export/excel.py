from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from llm_pricing.models import (
    BILL_TYPE_ORDER,
    BILL_TYPE_PRICE_FIELDS,
    COMMON_PRICE_COLUMNS,
    COMMON_TRAILING_COLUMNS,
    FIELD_DESCRIPTIONS,
    PRICE_COLUMNS,
    PRICE_IDENTITY_FIELDS,
    PRICE_VALUE_FIELDS,
    PriceRecord,
)

HEADER_ROW = 1
DESCRIPTION_ROW = 2
DATA_START_ROW = 3


def columns_for_bill_type(bill_type: str) -> list[str]:
    price_fields = BILL_TYPE_PRICE_FIELDS[bill_type]
    common_columns = [column for column in COMMON_PRICE_COLUMNS if column != "bill_type"]
    return [*common_columns, *price_fields, *COMMON_TRAILING_COLUMNS]


def sort_records_for_excel(records: list[PriceRecord]) -> list[PriceRecord]:
    return sorted(
        records,
        key=lambda record: (
            record.vendor_name,
            record.channel_name,
            record.model_type,
            record.model_name,
            record.traffic_type,
            record.bill_condition,
        ),
    )


def merge_history_records(
    current_records: list[PriceRecord],
    previous_records: list[PriceRecord],
) -> list[PriceRecord]:
    if not previous_records:
        return [record.model_copy(update={"is_history": 0}) for record in current_records]

    current_by_key = {_identity_key(record): record for record in current_records}
    previous_by_key = {_identity_key(record): record for record in previous_records}
    merged: list[PriceRecord] = []

    for key, current in current_by_key.items():
        previous = previous_by_key.get(key)
        if previous is not None and _price_signature(previous) != _price_signature(current):
            merged.append(previous.model_copy(update={"is_history": 1}))
        merged.append(current.model_copy(update={"is_history": 0}))

    for key, previous in previous_by_key.items():
        if key not in current_by_key:
            merged.append(previous.model_copy(update={"is_history": 1}))

    return merged


def load_excel_records(path: Path) -> list[PriceRecord]:
    workbook = load_workbook(path, data_only=True)
    records: list[PriceRecord] = []
    for sheet_name in workbook.sheetnames:
        if sheet_name == "summary":
            continue
        sheet = workbook[sheet_name]
        if sheet.max_row < 2:
            continue
        headers = [
            sheet.cell(row=HEADER_ROW, column=column).value
            for column in range(1, sheet.max_column + 1)
        ]
        required_columns = set(
            column for column in COMMON_PRICE_COLUMNS if column != "bill_type"
        ) | set(COMMON_TRAILING_COLUMNS)
        if not required_columns.issubset(set(headers)):
            continue
        has_bill_type_column = "bill_type" in headers
        if not has_bill_type_column and sheet_name not in BILL_TYPE_ORDER:
            continue
        previous_values: dict[str, object] = {}
        for row_index in range(2, sheet.max_row + 1):
            raw = {
                str(headers[column - 1]): sheet.cell(row=row_index, column=column).value
                for column in range(1, sheet.max_column + 1)
                if headers[column - 1] is not None
            }
            if not any(raw.get(column) is not None for column in PRICE_COLUMNS):
                continue
            if _is_description_row(raw):
                continue
            if not has_bill_type_column:
                raw["bill_type"] = sheet_name
            for merged_field in ("vendor_name", "channel_name"):
                if raw.get(merged_field) is None:
                    raw[merged_field] = previous_values.get(merged_field)
                else:
                    previous_values[merged_field] = raw[merged_field]
            payload = {column: _blank_to_none(raw.get(column)) for column in PRICE_COLUMNS}
            records.append(PriceRecord(**payload))
    return records


def export_excel(records: list[PriceRecord], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "summary"
    _write_summary(summary_sheet, records)

    grouped = _group_by_bill_type(records)
    for bill_type in BILL_TYPE_ORDER:
        sheet = workbook.create_sheet(title=bill_type)
        bill_records = sort_records_for_excel(grouped.get(bill_type, []))
        columns = columns_for_bill_type(bill_type)
        _write_header(sheet, columns)
        _write_description_row(sheet, columns)
        _write_rows(sheet, bill_records, columns)
        _merge_grouped_cells(sheet, bill_records)
        _apply_sheet_style(sheet, columns)
    workbook.save(output_path)
    return output_path


def _identity_key(record: PriceRecord) -> tuple[object, ...]:
    return tuple(getattr(record, field_name) for field_name in PRICE_IDENTITY_FIELDS)


def _price_signature(record: PriceRecord) -> tuple[object, ...]:
    return tuple(getattr(record, field_name) for field_name in PRICE_VALUE_FIELDS)


def _blank_to_none(value: object) -> object | None:
    if value == "":
        return None
    return value


def _is_description_row(raw: dict[str, object]) -> bool:
    matched_descriptions = sum(
        raw.get(column_name) == description
        for column_name, description in FIELD_DESCRIPTIONS.items()
    )
    return matched_descriptions >= 3


def _group_by_bill_type(records: list[PriceRecord]) -> dict[str, list[PriceRecord]]:
    grouped: dict[str, list[PriceRecord]] = {}
    for record in records:
        grouped.setdefault(record.bill_type, []).append(record)
    return grouped


def _write_summary(sheet: Worksheet, records: list[PriceRecord]) -> None:
    headers = ["bill_type", "record_count", "active_count", "history_count"]
    for column_index, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=column_index, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row_index, bill_type in enumerate(BILL_TYPE_ORDER, start=2):
        bill_records = [record for record in records if record.bill_type == bill_type]
        sheet.cell(row=row_index, column=1, value=bill_type)
        sheet.cell(row=row_index, column=2, value=len(bill_records))
        active_count = sum(1 for record in bill_records if record.is_history == 0)
        history_count = sum(1 for record in bill_records if record.is_history == 1)
        sheet.cell(row=row_index, column=3, value=active_count)
        sheet.cell(row=row_index, column=4, value=history_count)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:D{len(BILL_TYPE_ORDER) + 1}"
    sheet.column_dimensions["A"].width = 28
    for letter in ("B", "C", "D"):
        sheet.column_dimensions[letter].width = 14


def _write_header(sheet: Worksheet, columns: list[str]) -> None:
    for column_index, column_name in enumerate(columns, start=1):
        cell = sheet.cell(row=HEADER_ROW, column=column_index, value=column_name)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _write_description_row(sheet: Worksheet, columns: list[str]) -> None:
    for column_index, column_name in enumerate(columns, start=1):
        cell = sheet.cell(
            row=DESCRIPTION_ROW,
            column=column_index,
            value=FIELD_DESCRIPTIONS[column_name],
        )
        cell.fill = PatternFill("solid", fgColor="FFF2CC")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _write_rows(sheet: Worksheet, records: list[PriceRecord], columns: list[str]) -> None:
    for row_index, record in enumerate(records, start=DATA_START_ROW):
        row = record.to_excel_row()
        for column_index, column_name in enumerate(columns, start=1):
            value = row[column_name]
            cell = sheet.cell(row=row_index, column=column_index, value=value)
            cell.alignment = Alignment(vertical="center", wrap_text=column_name == "website_url")
            if column_name in PRICE_VALUE_FIELDS and value is not None:
                cell.number_format = "0.########"


def _merge_grouped_cells(sheet: Worksheet, records: list[PriceRecord]) -> None:
    _merge_column_by_key(sheet, records, column_index=1, key=lambda record: record.vendor_name)
    _merge_column_by_key(
        sheet,
        records,
        column_index=2,
        key=lambda record: (record.vendor_name, record.channel_name),
    )


def _merge_column_by_key(
    sheet: Worksheet,
    records: list[PriceRecord],
    column_index: int,
    key: Callable[[PriceRecord], Any],
) -> None:
    if not records:
        return

    group_start = DATA_START_ROW
    previous_key = key(records[0])
    for offset, record in enumerate(records[1:], start=DATA_START_ROW + 1):
        current_key = key(record)
        if current_key != previous_key:
            _merge_if_needed(sheet, group_start, offset - 1, column_index)
            group_start = offset
            previous_key = current_key
    _merge_if_needed(sheet, group_start, len(records) + DATA_START_ROW - 1, column_index)


def _merge_if_needed(sheet: Worksheet, start_row: int, end_row: int, column_index: int) -> None:
    if end_row <= start_row:
        return
    sheet.merge_cells(
        start_row=start_row,
        start_column=column_index,
        end_row=end_row,
        end_column=column_index,
    )
    sheet.cell(row=start_row, column=column_index).alignment = Alignment(
        horizontal="center",
        vertical="center",
        wrap_text=True,
    )


def _apply_sheet_style(sheet: Worksheet, columns: list[str]) -> None:
    sheet.freeze_panes = "A3"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{sheet.max_row}"
    for column_index, column_name in enumerate(columns, start=1):
        letter = get_column_letter(column_index)
        min_width, max_width = _width_bounds(column_name)
        max_text_length = max(
            _display_length(sheet.cell(row=row_index, column=column_index).value)
            for row_index in range(1, sheet.max_row + 1)
        )
        width = max(min_width, min(max_width, max_text_length + 2))
        sheet.column_dimensions[letter].width = width
        wrap_column = column_name == "website_url" or max_text_length + 2 > max_width
        if wrap_column:
            for row_index in range(1, sheet.max_row + 1):
                cell = sheet.cell(row=row_index, column=column_index)
                cell.alignment = Alignment(
                    horizontal=cell.alignment.horizontal,
                    vertical=cell.alignment.vertical or "center",
                    wrap_text=True,
                )


def _width_bounds(column_name: str) -> tuple[int, int]:
    if column_name == "website_url":
        return 40, 72
    if column_name in {"vendor_name", "channel_name", "model_name", "bill_condition"}:
        return 16, 40
    if column_name in PRICE_VALUE_FIELDS:
        return 14, 22
    return 12, 30


def _display_length(value: object) -> int:
    if value is None:
        return 0
    text = str(value)
    return max((len(part) for part in text.splitlines()), default=0)
