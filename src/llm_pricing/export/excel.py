from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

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

TITLE_ROW = 1
HEADER_ROW = 2
DESCRIPTION_ROW = 3
DATA_START_ROW = 4
METADATA_SHEETS = {"数据POC方案", "核心字段", "summary"}
SAMPLE_SHEET = "样本示例"
FULL_DATA_SHEET = "全量数据"
POC_EXPORT_COLUMNS = PRICE_COLUMNS[:26]
CORE_FIELDS = [
    ("vendor_name", "厂商名称", ""),
    ("channel_name", "渠道名称", "国内/海外；aws/vertexai/google等"),
    ("model_name", "模型名称", ""),
    ("model_type", "模型类型", ""),
    ("bill_type", "计费方式", ""),
    ("bill_condition", "计费阶梯", ""),
    ("traffic_type", "流量类型", ""),
    ("input_token_price", "输入token单价", "计费字段至少有一个有值"),
    ("output_token_price", "输出token单价", ""),
    ("thought_token_price", "思考token单价", ""),
    ("cache_read_price", "缓存读取单价", ""),
    ("cache_creation_price", "缓存创建单价", ""),
    ("cache_creation_5m_price", "5min缓存创建单价", ""),
    ("cache_creation_1h_price", "1h缓存创建单价", ""),
    ("currency", "货币单位", ""),
    ("website_url", "官网定价页地址", ""),
    ("effective_date", "价格生效日期", ""),
    ("is_history", "是否历史价格", ""),
]


def columns_for_bill_type(bill_type: str) -> list[str]:
    price_fields = BILL_TYPE_PRICE_FIELDS[bill_type]
    common_columns = [column for column in COMMON_PRICE_COLUMNS if column != "bill_type"]
    return [*common_columns, *price_fields, *COMMON_TRAILING_COLUMNS]


def family_sheet_name(record: PriceRecord) -> str:
    return _safe_sheet_title(_model_family(record))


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

    current_by_key = _unique_active_records(current_records, "current")
    previous_active_by_key = _unique_active_records(
        [record for record in previous_records if record.is_history == 0],
        "previous",
    )
    merged = _dedupe_records(
        [
            record.model_copy(update={"is_history": 1})
            for record in previous_records
            if record.is_history == 1
        ]
    )

    for key, current in current_by_key.items():
        previous = previous_active_by_key.get(key)
        if previous is not None and _price_signature(previous) != _price_signature(current):
            merged.append(previous.model_copy(update={"is_history": 1}))
            merged.append(current.model_copy(update={"is_history": 0}))
            continue
        if previous is not None:
            merged.append(
                current.model_copy(
                    update={
                        "effective_date": previous.effective_date,
                        "is_history": 0,
                    }
                )
            )
            continue
        merged.append(current.model_copy(update={"is_history": 0}))

    for key, previous in previous_active_by_key.items():
        if key not in current_by_key:
            merged.append(previous.model_copy(update={"is_history": 1}))

    return merged


def _unique_active_records(
    records: list[PriceRecord],
    label: str,
) -> dict[tuple[object, ...], PriceRecord]:
    by_key: dict[tuple[object, ...], PriceRecord] = {}
    for record in records:
        key = _identity_key(record)
        if key in by_key:
            raise ValueError(f"duplicate active price identity in {label} records")
        by_key[key] = record
    return by_key


def _dedupe_records(records: list[PriceRecord]) -> list[PriceRecord]:
    deduped: list[PriceRecord] = []
    seen: set[tuple[object, ...]] = set()
    for record in records:
        key = tuple(record.model_dump().items())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def load_excel_records(path: Path) -> list[PriceRecord]:
    workbook = load_workbook(path, data_only=True)
    records: list[PriceRecord] = []
    if FULL_DATA_SHEET in workbook.sheetnames:
        sheet_names = [FULL_DATA_SHEET]
    elif SAMPLE_SHEET in workbook.sheetnames:
        sheet_names = [SAMPLE_SHEET]
    else:
        sheet_names = workbook.sheetnames
    for sheet_name in sheet_names:
        if sheet_name in METADATA_SHEETS:
            continue
        sheet = workbook[sheet_name]
        header_row = _find_header_row(sheet)
        if header_row is None:
            continue
        headers = [
            sheet.cell(row=header_row, column=column).value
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
        for row_index in range(header_row + 1, sheet.max_row + 1):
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
            payload = {
                column: _normalize_loaded_value(column, _blank_to_none(raw.get(column)))
                for column in PRICE_COLUMNS
            }
            records.append(PriceRecord(**payload))
    return records


def export_excel(records: list[PriceRecord], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "数据POC方案"
    _write_poc_summary(summary_sheet, records)

    core_sheet = workbook.create_sheet(title="核心字段")
    _write_core_fields(core_sheet)

    sample_sheet = workbook.create_sheet(title=SAMPLE_SHEET)
    gemini_records = [record for record in records if family_sheet_name(record) == "gemini系列"]
    _write_price_sheet(
        sample_sheet,
        sort_records_for_excel(gemini_records),
        PRICE_COLUMNS,
        "爬取gemini系列所有模型计费内容返回格式示例",
    )

    full_data_sheet = workbook.create_sheet(title=FULL_DATA_SHEET)
    _write_price_sheet(
        full_data_sheet,
        sort_records_for_excel(records),
        PRICE_COLUMNS,
        "所有模型官网价格全量数据",
    )

    grouped = _group_by_family(records)
    for sheet_name in sorted(grouped):
        sheet = workbook.create_sheet(title=sheet_name)
        family_records = sort_records_for_excel(grouped[sheet_name])
        _write_price_sheet(
            sheet,
            family_records,
            PRICE_COLUMNS,
            f"爬取{sheet_name}所有模型计费内容返回格式示例",
        )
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


def _normalize_loaded_value(column: str, value: object | None) -> object | None:
    if value is None:
        return None
    if column == "effective_date" and isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if column == "effective_date" and isinstance(value, date):
        return value.isoformat()
    if column == "update_time" and isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if column == "bill_type" and isinstance(value, str):
        return value.replace("（", "(").replace("）", ")")
    if column == "traffic_type" and isinstance(value, str):
        traffic_types = {
            "ON_DEMAND": "standard",
            "STANDARD": "standard",
            "BATCH": "batch",
            "PRIORITY": "priority",
            "FLEX": "flex",
        }
        return traffic_types.get(value.upper(), value)
    return value


def _is_description_row(raw: dict[str, object]) -> bool:
    matched_descriptions = sum(
        raw.get(column_name) == description
        for column_name, description in FIELD_DESCRIPTIONS.items()
    )
    return matched_descriptions >= 3


def _find_header_row(sheet: Worksheet) -> int | None:
    required_columns = {"vendor_name", "channel_name", "model_name", "currency", "is_history"}
    for row_index in range(1, min(sheet.max_row, 8) + 1):
        headers = {
            sheet.cell(row=row_index, column=column).value
            for column in range(1, sheet.max_column + 1)
        }
        if required_columns.issubset(headers):
            return row_index
    return None


def _group_by_bill_type(records: list[PriceRecord]) -> dict[str, list[PriceRecord]]:
    grouped: dict[str, list[PriceRecord]] = {}
    for record in records:
        grouped.setdefault(record.bill_type, []).append(record)
    return grouped


def _group_by_family(records: list[PriceRecord]) -> dict[str, list[PriceRecord]]:
    grouped: dict[str, list[PriceRecord]] = {}
    for record in records:
        grouped.setdefault(family_sheet_name(record), []).append(record)
    return grouped


def _model_family(record: PriceRecord) -> str:
    model_name = record.model_name.lower()
    vendor_name = record.vendor_name.lower()

    if "mureka" in vendor_name:
        return "mureka系列"

    if "openai" in vendor_name and re.match(r"^o\d(?:\b|[- ])", model_name):
        return "o系列"

    model_rules = [
        ("gpt-image", "gpt-image系列"),
        ("computer-use", "computer-use系列"),
        ("chat-latest", "GPT系列"),
        ("sora", "sora系列"),
        ("dall-e", "DALL-E系列"),
        ("veo", "veo系列"),
        ("imagen", "imagen系列"),
        ("lyria", "lyria系列"),
        ("claude", "claude系列"),
        ("gemini", "gemini系列"),
        ("gpt", "GPT系列"),
        ("whisper", "whisper系列"),
        ("tts", "TTS系列"),
        ("llama", "llama系列"),
        ("deepseek", "deepseek系列"),
        ("doubao", "doubao系列"),
        ("moonshot", "kimi系列"),
        ("kimi", "kimi系列"),
        ("hailuo", "hailuo系列"),
        ("minimax", "minimax系列"),
        ("glm", "glm系列"),
        ("kling", "kling系列"),
        ("mureka", "mureka系列"),
        ("flux", "flux系列"),
        ("midjourney", "midjourney系列"),
    ]
    for marker, family in model_rules:
        if marker in model_name:
            return family

    vendor_families = [
        ("minimax", "minimax系列"),
        ("volcengine", "doubao系列"),
        ("kling", "kling系列"),
        ("mureka", "mureka系列"),
        ("black forest labs", "flux系列"),
        ("midjourney", "midjourney系列"),
    ]
    for marker, family in vendor_families:
        if marker in vendor_name:
            return family

    match = re.search(r"[a-z0-9]+", model_name)
    if match:
        return f"{match.group(0)}系列"
    return f"{record.vendor_name}系列"


def _safe_sheet_title(value: str) -> str:
    title = re.sub(r"[\[\]:*?/\\]", "_", value).strip()
    if not title:
        title = "unknown系列"
    return title[:31]


def _write_poc_summary(sheet: Worksheet, records: list[PriceRecord]) -> None:
    current_records = [record for record in records if record.is_history == 0]
    sheet.cell(row=1, column=1, value="对我方所需的模型官网价格数据，供应商需提供以下统计指标：")
    headers = ["指标", "统计值", "说明", "备注"]
    for column_index, header in enumerate(headers, start=1):
        cell = sheet.cell(row=2, column=column_index, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    rows = [
        (
            "覆盖模型数",
            len({record.model_name for record in current_records}),
            "对所有行记录按模型名称去重统计，需覆盖主流生文/生图/视频/音频模型",
            "",
        ),
        (
            "覆盖厂商数",
            len({record.vendor_name for record in current_records}),
            "对所有行记录按厂商名称去重统计，需覆盖国内外主流厂商",
            "国外：OpenAI/Anthropic/Google/Meta等\n国内：智谱/字节/月之暗面/MiniMax等",
        ),
        (
            "覆盖渠道数",
            len({record.channel_name for record in current_records}),
            "对所有行记录按渠道名称去重统计，覆盖渠道数",
            "anthropic/openai/aws/vertexai/google/azure等",
        ),
        (
            "最近1个月新采集模型数",
            _recent_record_count(current_records),
            "统计最近1个月(基于价格生效日期)新增的模型定价记录数",
            "反映对新模型发布的跟踪能力",
        ),
        (
            "核心字段非空率",
            _core_field_fill_rate(current_records),
            "按核心字段表中的字段统计非空率",
            "",
        ),
        ("运维修复时长", "", "官网页面变化导致采集失败后的平均修复时长", "需结合运维记录人工维护"),
        (
            "种子抽样",
            "",
            "样本示例工作表输出Gemini系列各渠道全部当前计费记录，供采购方抽样核对官网",
            "抽样准确性结果由采购方人工填写",
        ),
    ]
    for row_index, row in enumerate(rows, start=3):
        for column_index, value in enumerate(row, start=1):
            cell = sheet.cell(row=row_index, column=column_index, value=value)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
    reminder_row = len(rows) + 3
    reminder_cell = sheet.cell(
        row=reminder_row,
        column=1,
        value=(
            "重要提醒：以上统计值均为承诺项，请慎重填写。"
            "如中标，将签入商务合同中作为履约条款，如违约则我司保留追责的权利。"
        ),
    )
    reminder_cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.freeze_panes = "A3"
    sheet.auto_filter.ref = f"A2:D{reminder_row}"
    sheet.column_dimensions["A"].width = 28
    sheet.column_dimensions["B"].width = 18
    sheet.column_dimensions["C"].width = 56
    sheet.column_dimensions["D"].width = 48


def _write_core_fields(sheet: Worksheet) -> None:
    sheet.cell(row=1, column=1, value="我方所需的模型官网价格数据核心字段：")
    headers = ["序号", "字段名", "字段描述", "备注"]
    for column_index, header in enumerate(headers, start=1):
        cell = sheet.cell(row=2, column=column_index, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row_index, (field_name, description, remark) in enumerate(CORE_FIELDS, start=3):
        values = [row_index - 2, field_name, description, remark]
        for column_index, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_index, column=column_index, value=value)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.freeze_panes = "A3"
    sheet.auto_filter.ref = f"A2:D{len(CORE_FIELDS) + 2}"
    widths = [10, 28, 28, 36]
    for column_index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column_index)].width = width


def _write_price_sheet(
    sheet: Worksheet,
    records: list[PriceRecord],
    columns: list[str],
    title: str,
) -> None:
    title_cell = sheet.cell(row=TITLE_ROW, column=1, value=title)
    title_cell.font = Font(bold=True, size=12)
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    _write_header(sheet, columns)
    _write_description_row(sheet, columns)
    _write_rows(sheet, records, columns)
    _apply_sheet_style(sheet, columns)


def _recent_record_count(records: list[PriceRecord]) -> int:
    cutoff = datetime.now().date() - timedelta(days=30)
    model_names: set[str] = set()
    for record in records:
        try:
            effective_date = datetime.strptime(record.effective_date, "%Y-%m-%d").date()
        except ValueError:
            continue
        if effective_date >= cutoff:
            model_names.add(record.model_name)
    return len(model_names)


def _core_field_fill_rate(records: list[PriceRecord]) -> str:
    if not records:
        return "0.00%"
    total = len(records) * len(CORE_FIELDS)
    filled = 0
    for record in records:
        has_any_price = any(
            getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS
        )
        for field_name, _, _ in CORE_FIELDS:
            if field_name in PRICE_VALUE_FIELDS:
                if has_any_price:
                    filled += 1
                continue
            value = getattr(record, field_name)
            if value is not None and value != "":
                filled += 1
    return f"{filled / total:.2%}"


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


def _apply_sheet_style(sheet: Worksheet, columns: list[str]) -> None:
    sheet.freeze_panes = "A4"
    sheet.auto_filter.ref = f"A2:{get_column_letter(len(columns))}{sheet.max_row}"
    description_lines = max(
        len(FIELD_DESCRIPTIONS[column_name].splitlines()) for column_name in columns
    )
    sheet.row_dimensions[TITLE_ROW].height = 22
    sheet.row_dimensions[HEADER_ROW].height = 30
    sheet.row_dimensions[DESCRIPTION_ROW].height = max(30, description_lines * 15)
    for column_index, column_name in enumerate(columns, start=1):
        letter = get_column_letter(column_index)
        min_width, max_width = _width_bounds(column_name)
        max_text_length = max(
            _display_length(sheet.cell(row=row_index, column=column_index).value)
            for row_index in range(2, sheet.max_row + 1)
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
        return 14, 30
    return 12, 30


def _display_length(value: object) -> int:
    if value is None:
        return 0
    text = str(value)
    return max((_display_line_length(part) for part in text.splitlines()), default=0)


def _display_line_length(value: str) -> int:
    width = 0
    for character in value:
        if unicodedata.combining(character):
            continue
        width += 2 if unicodedata.east_asian_width(character) in {"W", "F"} else 1
    return width
