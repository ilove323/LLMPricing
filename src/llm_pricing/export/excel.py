from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from llm_pricing.models import PRICE_COLUMNS, PRICE_VALUE_FIELDS, PriceRecord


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


def export_excel(records: list[PriceRecord], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sorted_records = sort_records_for_excel(records)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "pricing"
    _write_header(sheet)
    _write_rows(sheet, sorted_records)
    _merge_grouped_cells(sheet, sorted_records)
    _apply_sheet_style(sheet)
    workbook.save(output_path)
    return output_path


def _write_header(sheet: Worksheet) -> None:
    for column_index, column_name in enumerate(PRICE_COLUMNS, start=1):
        cell = sheet.cell(row=1, column=column_index, value=column_name)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _write_rows(sheet: Worksheet, records: list[PriceRecord]) -> None:
    for row_index, record in enumerate(records, start=2):
        row = record.to_excel_row()
        for column_index, column_name in enumerate(PRICE_COLUMNS, start=1):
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

    group_start = 2
    previous_key = key(records[0])
    for offset, record in enumerate(records[1:], start=3):
        current_key = key(record)
        if current_key != previous_key:
            _merge_if_needed(sheet, group_start, offset - 1, column_index)
            group_start = offset
            previous_key = current_key
    _merge_if_needed(sheet, group_start, len(records) + 1, column_index)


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


def _apply_sheet_style(sheet: Worksheet) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(PRICE_COLUMNS))}{sheet.max_row}"
    for column_index, column_name in enumerate(PRICE_COLUMNS, start=1):
        letter = get_column_letter(column_index)
        if column_name == "website_url":
            sheet.column_dimensions[letter].width = 48
        elif column_name in {"vendor_name", "channel_name", "model_name", "bill_condition"}:
            sheet.column_dimensions[letter].width = 24
        else:
            sheet.column_dimensions[letter].width = max(14, min(28, len(column_name) + 2))
