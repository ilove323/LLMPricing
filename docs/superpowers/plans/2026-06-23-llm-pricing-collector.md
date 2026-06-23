# LLM Pricing Collector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个不落库的大模型官方价格采集 CLI，按配置采集各品牌渠道官方价格并直接导出带合并单元格的 Excel。

**Architecture:** 项目采用 Python CLI + YAML 配置 + 品牌渠道级 collector + Excel 导出器。每个品牌的每个渠道都有独立 collector，例如 `openai_openai`、`openai_azure`、`anthropic_anthropic`；公共模块只负责配置校验、数据模型、分页工具、字段校验和 Excel 导出。

**Tech Stack:** Python 3.11+、Typer、PyYAML、httpx、beautifulsoup4、openpyxl、pytest、respx、ruff。

## Global Constraints

- 第一版不建设数据库、不提供查询 API、不提供管理后台。
- 每次运行读取 `configs/pricing_sources.yaml`，实时采集官方价格，直接生成 Excel 文件。
- 品牌、渠道、价格网页地址维护在专门配置文件中，代码中不硬编码官网价格 URL。
- 每个品牌的每个渠道使用独立 collector；不设置品牌级 collector，也不设置跨品牌通用 collector 作为正式采集入口。
- 查询分页 API 时，从第一版开始实现分页采集，不能假设单页包含全部结果。
- 输出 Excel 使用 Word 需求中的字段集合和字段顺序。
- 输出 Excel 中 `vendor_name` 和 `channel_name` 按连续相同值纵向合并单元格。
- 不适用的价格字段留空，不填 `0`。
- 无阶梯计费时 `bill_condition` 填 `default`。
- 默认流量类型为 `standard`。
- 第一版不落库，因此默认 `is_history` 为 `0`。

---

## File Structure

```text
LLMPricing/
  pyproject.toml
  README.md
  configs/
    pricing_sources.yaml
  src/
    llm_pricing/
      __init__.py
      cli.py
      config.py
      models.py
      validate.py
      http.py
      collectors/
        __init__.py
        base.py
        registry.py
        openai_openai.py
        anthropic_anthropic.py
      export/
        __init__.py
        excel.py
      parsers/
        __init__.py
        money.py
  tests/
    fixtures/
      anthropic_pricing.html
      openai_pricing.html
    collectors/
      test_anthropic_anthropic.py
      test_openai_openai.py
    test_cli.py
    test_config.py
    test_excel_export.py
    test_http.py
    test_validate.py
```

职责说明：

- `pyproject.toml`：包元数据、依赖、CLI 入口、pytest 和 ruff 配置。
- `configs/pricing_sources.yaml`：品牌、渠道、价格网页、collector 和启用状态配置。
- `models.py`：`PriceRecord`、`ChannelSource`、`RunContext` 等核心数据模型。
- `config.py`：读取 YAML 配置并校验结构。
- `validate.py`：校验必填字段、枚举、价格字段和排序。
- `http.py`：HTTP 获取和分页 API 工具。
- `collectors/base.py`：collector 协议和基类。
- `collectors/registry.py`：collector 名称到实例的注册表。
- `collectors/openai_openai.py`：OpenAI 官方渠道 collector 示例。
- `collectors/anthropic_anthropic.py`：Anthropic 官方渠道 collector 示例。
- `export/excel.py`：Excel 写入、表头、样式、筛选、冻结、列宽和合并单元格。
- `cli.py`：命令行入口，串联配置、collector、校验和导出。

---

### Task 1: Project Scaffold

**Files:**
- Create: `pyproject.toml`
- Create: `README.md`
- Create: `src/llm_pricing/__init__.py`
- Create: `tests/test_cli.py`

**Interfaces:**
- Produces: CLI 命令 `llm-pricing`，由 `llm_pricing.cli:app` 暴露。
- Produces: 包版本常量 `llm_pricing.__version__: str`。

- [ ] **Step 1: Write the failing CLI import test**

Create `tests/test_cli.py`:

```python
from typer.testing import CliRunner

from llm_pricing.cli import app


def test_cli_help_displays_collect_command() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "collect" in result.stdout
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
pytest tests/test_cli.py::test_cli_help_displays_collect_command -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'llm_pricing'`.

- [ ] **Step 3: Add package scaffold and dependencies**

Create `pyproject.toml`:

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "llm-pricing"
version = "0.1.0"
description = "Collect official LLM pricing pages and export normalized Excel snapshots."
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
  "beautifulsoup4>=4.12.3",
  "httpx>=0.27.0",
  "openpyxl>=3.1.5",
  "PyYAML>=6.0.2",
  "typer>=0.12.5",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.3.3",
  "respx>=0.21.1",
  "ruff>=0.6.9",
]

[project.scripts]
llm-pricing = "llm_pricing.cli:app"

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
```

Create `README.md`:

```markdown
# LLMPricing

配置驱动的大模型官方价格采集工具。第一版不落库，运行后直接导出 Excel 快照。
```

Create `src/llm_pricing/__init__.py`:

```python
__version__ = "0.1.0"
```

Create `src/llm_pricing/cli.py`:

```python
import typer

app = typer.Typer(help="Collect official LLM pricing and export Excel snapshots.")


@app.command()
def collect() -> None:
    """Collect pricing records and export an Excel file."""
    typer.echo("collector is not wired yet")
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
pytest tests/test_cli.py::test_cli_help_displays_collect_command -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add pyproject.toml README.md src/llm_pricing/__init__.py src/llm_pricing/cli.py tests/test_cli.py
git commit -m "chore: scaffold pricing collector project"
```

---

### Task 2: Core Models and Validation

**Files:**
- Create: `src/llm_pricing/models.py`
- Create: `src/llm_pricing/validate.py`
- Create: `tests/test_validate.py`

**Interfaces:**
- Consumes: package namespace from Task 1.
- Produces: `PriceRecord`, `ChannelSource`, `RunContext`, `PRICE_COLUMNS`, `PRICE_VALUE_FIELDS`, `BILL_TYPES`, `TRAFFIC_TYPES`.
- Produces: `validate_records(records: list[PriceRecord]) -> list[PriceRecord]`.

- [ ] **Step 1: Write failing validation tests**

Create `tests/test_validate.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_validate.py -v
```

Expected: FAIL with `ModuleNotFoundError` for `llm_pricing.models`.

- [ ] **Step 3: Implement models and validation**

Create `src/llm_pricing/models.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

PRICE_COLUMNS = [
    "vendor_name",
    "channel_name",
    "model_name",
    "model_type",
    "bill_type",
    "bill_condition",
    "traffic_type",
    "input_token_price",
    "output_token_price",
    "thought_token_price",
    "cache_read_price",
    "cache_creation_price",
    "cache_creation_5m_price",
    "cache_creation_1h_price",
    "input_audio_price",
    "video_count_price",
    "video_duration_price",
    "image_gen_price",
    "char_input_price",
    "audio_duration_price",
    "credits_unit_price",
    "currency",
    "website_url",
    "effective_date",
    "update_time",
    "is_history",
]

PRICE_VALUE_FIELDS = [
    "input_token_price",
    "output_token_price",
    "thought_token_price",
    "cache_read_price",
    "cache_creation_price",
    "cache_creation_5m_price",
    "cache_creation_1h_price",
    "input_audio_price",
    "video_count_price",
    "video_duration_price",
    "image_gen_price",
    "char_input_price",
    "audio_duration_price",
    "credits_unit_price",
]

BILL_TYPES = {
    "按输入输出tokens(百万)",
    "按视频生成时长(秒)",
    "按视频生成条数(条)",
    "按图片生成数量(张)",
    "按输入字符长度(万)",
    "按音频生成时长(时)",
    "按生成消耗积分(个)",
}

TRAFFIC_TYPES = {"standard", "priority", "batch"}


class PriceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor_name: str
    channel_name: str
    model_name: str
    model_type: str
    bill_type: str
    bill_condition: str = "default"
    traffic_type: str = "standard"
    input_token_price: float | None = None
    output_token_price: float | None = None
    thought_token_price: float | None = None
    cache_read_price: float | None = None
    cache_creation_price: float | None = None
    cache_creation_5m_price: float | None = None
    cache_creation_1h_price: float | None = None
    input_audio_price: float | None = None
    video_count_price: float | None = None
    video_duration_price: float | None = None
    image_gen_price: float | None = None
    char_input_price: float | None = None
    audio_duration_price: float | None = None
    credits_unit_price: float | None = None
    currency: str
    website_url: str
    effective_date: str
    update_time: str
    is_history: int = 0

    def to_excel_row(self) -> dict[str, Any]:
        return {column: getattr(self, column) for column in PRICE_COLUMNS}


@dataclass(frozen=True)
class ChannelSource:
    vendor_name: str
    default_currency: str
    channel_name: str
    website_url: str
    collector: str
    enabled: bool = True


@dataclass(frozen=True)
class RunContext:
    update_time: datetime
    timeout_seconds: float = 30.0
    max_pages: int = 100
```

Modify `pyproject.toml` dependency list:

```toml
dependencies = [
  "beautifulsoup4>=4.12.3",
  "httpx>=0.27.0",
  "openpyxl>=3.1.5",
  "pydantic>=2.9.2",
  "PyYAML>=6.0.2",
  "typer>=0.12.5",
]
```

Create `src/llm_pricing/validate.py`:

```python
from __future__ import annotations

from llm_pricing.models import BILL_TYPES, PRICE_VALUE_FIELDS, PriceRecord, TRAFFIC_TYPES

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
    if record.traffic_type not in TRAFFIC_TYPES:
        raise ValueError(f"record {index} invalid traffic_type: {record.traffic_type}")
    if record.is_history not in {0, 1}:
        raise ValueError(f"record {index} invalid is_history: {record.is_history}")


def _validate_price_fields(record: PriceRecord, index: int) -> None:
    has_price = any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
    if not has_price:
        raise ValueError(f"record {index} must have at least one price field")
```

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
pytest tests/test_validate.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add pyproject.toml src/llm_pricing/models.py src/llm_pricing/validate.py tests/test_validate.py
git commit -m "feat: add pricing record validation"
```

---

### Task 3: Config Loading and Collector Registry

**Files:**
- Create: `configs/pricing_sources.yaml`
- Create: `src/llm_pricing/config.py`
- Create: `src/llm_pricing/collectors/__init__.py`
- Create: `src/llm_pricing/collectors/base.py`
- Create: `src/llm_pricing/collectors/registry.py`
- Create: `tests/test_config.py`

**Interfaces:**
- Consumes: `ChannelSource`, `RunContext`, `PriceRecord` from Task 2.
- Produces: `load_sources(path: Path) -> list[ChannelSource]`.
- Produces: `Collector.collect(source: ChannelSource, context: RunContext) -> list[PriceRecord]`.
- Produces: `CollectorRegistry.get(name: str) -> Collector`.

- [ ] **Step 1: Write failing config and registry tests**

Create `tests/test_config.py`:

```python
from pathlib import Path

import pytest

from llm_pricing.config import load_sources
from llm_pricing.collectors.registry import CollectorRegistry


def test_load_sources_flattens_enabled_brand_channels(tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
      - channel_name: azure
        website_url: https://azure.microsoft.com/pricing/details/cognitive-services/openai-service/
        collector: openai_azure
        enabled: false
""",
        encoding="utf-8",
    )

    sources = load_sources(config_path)

    assert len(sources) == 1
    assert sources[0].vendor_name == "OpenAI"
    assert sources[0].channel_name == "openai"
    assert sources[0].collector == "openai_openai"


def test_load_sources_rejects_collector_name_that_does_not_match_brand_channel(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: anthropic_anthropic
        enabled: true
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="collector must start with normalized vendor and channel"):
        load_sources(config_path)


def test_registry_raises_for_unknown_collector() -> None:
    registry = CollectorRegistry({})

    with pytest.raises(KeyError, match="unknown collector"):
        registry.get("missing_collector")
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_config.py -v
```

Expected: FAIL with `ModuleNotFoundError` for `llm_pricing.config`.

- [ ] **Step 3: Implement config loading and registry**

Create `configs/pricing_sources.yaml`:

```yaml
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true

  - vendor_name: Anthropic
    default_currency: USD
    channels:
      - channel_name: anthropic
        website_url: https://docs.anthropic.com/en/docs/about-claude/pricing
        collector: anthropic_anthropic
        enabled: true
```

Create `src/llm_pricing/config.py`:

```python
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from llm_pricing.models import ChannelSource


def load_sources(path: Path) -> list[ChannelSource]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("brands"), list):
        raise ValueError("config must contain a brands list")

    sources: list[ChannelSource] = []
    for brand in raw["brands"]:
        vendor_name = _required_str(brand, "vendor_name")
        default_currency = _required_str(brand, "default_currency")
        channels = brand.get("channels")
        if not isinstance(channels, list):
            raise ValueError(f"{vendor_name}.channels must be a list")

        for channel in channels:
            enabled = bool(channel.get("enabled", True))
            if not enabled:
                continue
            channel_name = _required_str(channel, "channel_name")
            collector = _required_str(channel, "collector")
            expected_prefix = f"{_normalize_name(vendor_name)}_{_normalize_name(channel_name)}"
            if not collector.startswith(expected_prefix):
                raise ValueError(
                    "collector must start with normalized vendor and channel: "
                    f"expected prefix {expected_prefix}, got {collector}"
                )
            sources.append(
                ChannelSource(
                    vendor_name=vendor_name,
                    default_currency=default_currency,
                    channel_name=channel_name,
                    website_url=_required_str(channel, "website_url"),
                    collector=collector,
                    enabled=enabled,
                )
            )
    return sources


def _required_str(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or value == "":
        raise ValueError(f"missing required string field: {key}")
    return value


def _normalize_name(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return normalized
```

Create `src/llm_pricing/collectors/__init__.py`:

```python
from llm_pricing.collectors.base import Collector
from llm_pricing.collectors.registry import CollectorRegistry

__all__ = ["Collector", "CollectorRegistry"]
```

Create `src/llm_pricing/collectors/base.py`:

```python
from __future__ import annotations

from typing import Protocol

from llm_pricing.models import ChannelSource, PriceRecord, RunContext


class Collector(Protocol):
    name: str

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        """Collect normalized pricing records for one brand and one channel."""
```

Create `src/llm_pricing/collectors/registry.py`:

```python
from __future__ import annotations

from llm_pricing.collectors.base import Collector


class CollectorRegistry:
    def __init__(self, collectors: dict[str, Collector]) -> None:
        self._collectors = collectors

    def get(self, name: str) -> Collector:
        try:
            return self._collectors[name]
        except KeyError as exc:
            raise KeyError(f"unknown collector: {name}") from exc
```

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
pytest tests/test_config.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add configs/pricing_sources.yaml src/llm_pricing/config.py src/llm_pricing/collectors tests/test_config.py
git commit -m "feat: load brand channel source config"
```

---

### Task 4: Excel Export With Merged Vendor and Channel Cells

**Files:**
- Create: `src/llm_pricing/export/__init__.py`
- Create: `src/llm_pricing/export/excel.py`
- Create: `tests/test_excel_export.py`

**Interfaces:**
- Consumes: `PriceRecord`, `PRICE_COLUMNS` from Task 2.
- Produces: `sort_records_for_excel(records: list[PriceRecord]) -> list[PriceRecord]`.
- Produces: `export_excel(records: list[PriceRecord], output_path: Path) -> Path`.

- [ ] **Step 1: Write failing Excel export tests**

Create `tests/test_excel_export.py`:

```python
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

    assert [(record.vendor_name, record.channel_name, record.model_name) for record in sorted_records] == [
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
    assert [sheet.cell(row=1, column=index).value for index in range(1, len(PRICE_COLUMNS) + 1)] == PRICE_COLUMNS
    assert "A3:A5" in {str(range_ref) for range_ref in sheet.merged_cells.ranges}
    assert "B4:B5" in {str(range_ref) for range_ref in sheet.merged_cells.ranges}
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == f"A1:Z{sheet.max_row}"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_excel_export.py -v
```

Expected: FAIL with `ModuleNotFoundError` for `llm_pricing.export`.

- [ ] **Step 3: Implement Excel exporter**

Create `src/llm_pricing/export/__init__.py`:

```python
from llm_pricing.export.excel import export_excel, sort_records_for_excel

__all__ = ["export_excel", "sort_records_for_excel"]
```

Create `src/llm_pricing/export/excel.py`:

```python
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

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


def _write_header(sheet) -> None:
    for column_index, column_name in enumerate(PRICE_COLUMNS, start=1):
        cell = sheet.cell(row=1, column=column_index, value=column_name)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _write_rows(sheet, records: list[PriceRecord]) -> None:
    for row_index, record in enumerate(records, start=2):
        row = record.to_excel_row()
        for column_index, column_name in enumerate(PRICE_COLUMNS, start=1):
            value = row[column_name]
            cell = sheet.cell(row=row_index, column=column_index, value=value)
            cell.alignment = Alignment(vertical="center", wrap_text=column_name == "website_url")
            if column_name in PRICE_VALUE_FIELDS and value is not None:
                cell.number_format = "0.########"


def _merge_grouped_cells(sheet, records: list[PriceRecord]) -> None:
    _merge_column_by_key(sheet, records, column_index=1, key=lambda record: record.vendor_name)
    _merge_column_by_key(
        sheet,
        records,
        column_index=2,
        key=lambda record: (record.vendor_name, record.channel_name),
    )


def _merge_column_by_key(sheet, records: list[PriceRecord], column_index: int, key) -> None:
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


def _merge_if_needed(sheet, start_row: int, end_row: int, column_index: int) -> None:
    if end_row <= start_row:
        return
    sheet.merge_cells(start_row=start_row, start_column=column_index, end_row=end_row, end_column=column_index)
    sheet.cell(row=start_row, column=column_index).alignment = Alignment(
        horizontal="center",
        vertical="center",
        wrap_text=True,
    )


def _apply_sheet_style(sheet) -> None:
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
pytest tests/test_excel_export.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add src/llm_pricing/export tests/test_excel_export.py
git commit -m "feat: export pricing records to excel"
```

---

### Task 5: HTTP Pagination Utilities

**Files:**
- Create: `src/llm_pricing/http.py`
- Create: `tests/test_http.py`

**Interfaces:**
- Consumes: `RunContext` from Task 2.
- Produces: `fetch_text(url: str, timeout_seconds: float) -> str`.
- Produces: `collect_paginated(fetch_page, extract_items, extract_next_cursor, max_pages) -> list[dict]`.

- [ ] **Step 1: Write failing pagination tests**

Create `tests/test_http.py`:

```python
import pytest

from llm_pricing.http import collect_paginated


def test_collect_paginated_reads_every_cursor_page() -> None:
    pages = {
        None: {"items": [{"id": 1}], "next": "cursor-2"},
        "cursor-2": {"items": [{"id": 2}], "next": None},
    }

    records = collect_paginated(
        fetch_page=lambda cursor, page_number: pages[cursor],
        extract_items=lambda page: page["items"],
        extract_next_cursor=lambda page: page["next"],
        max_pages=10,
    )

    assert records == [{"id": 1}, {"id": 2}]


def test_collect_paginated_stops_at_max_pages() -> None:
    with pytest.raises(RuntimeError, match="maximum page count"):
        collect_paginated(
            fetch_page=lambda cursor, page_number: {"items": [{"page": page_number}], "next": "again"},
            extract_items=lambda page: page["items"],
            extract_next_cursor=lambda page: page["next"],
            max_pages=2,
        )
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_http.py -v
```

Expected: FAIL with `ModuleNotFoundError` for `llm_pricing.http`.

- [ ] **Step 3: Implement HTTP and pagination utilities**

Create `src/llm_pricing/http.py`:

```python
from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

import httpx

Page = TypeVar("Page")
Item = TypeVar("Item")


def fetch_text(url: str, timeout_seconds: float = 30.0) -> str:
    response = httpx.get(
        url,
        timeout=timeout_seconds,
        headers={"User-Agent": "LLMPricing/0.1"},
        follow_redirects=True,
    )
    response.raise_for_status()
    return response.text


def collect_paginated(
    fetch_page: Callable[[str | None, int], Page],
    extract_items: Callable[[Page], list[Item]],
    extract_next_cursor: Callable[[Page], str | None],
    max_pages: int,
) -> list[Item]:
    cursor: str | None = None
    page_number = 1
    items: list[Item] = []

    while True:
        if page_number > max_pages:
            raise RuntimeError(f"reached maximum page count: {max_pages}")
        page = fetch_page(cursor, page_number)
        items.extend(extract_items(page))
        next_cursor = extract_next_cursor(page)
        if next_cursor is None:
            break
        cursor = next_cursor
        page_number += 1

    return items
```

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
pytest tests/test_http.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add src/llm_pricing/http.py tests/test_http.py
git commit -m "feat: add paginated collection helper"
```

---

### Task 6: Brand Channel Collector Examples

**Files:**
- Create: `src/llm_pricing/parsers/__init__.py`
- Create: `src/llm_pricing/parsers/money.py`
- Create: `src/llm_pricing/collectors/openai_openai.py`
- Create: `src/llm_pricing/collectors/anthropic_anthropic.py`
- Modify: `src/llm_pricing/collectors/registry.py`
- Create: `tests/fixtures/openai_pricing.html`
- Create: `tests/fixtures/anthropic_pricing.html`
- Create: `tests/collectors/test_openai_openai.py`
- Create: `tests/collectors/test_anthropic_anthropic.py`

**Interfaces:**
- Consumes: `fetch_text`, `ChannelSource`, `PriceRecord`, `RunContext`.
- Produces: `parse_price_per_million(value: str) -> float`.
- Produces: `OpenAIOpenAICollector.collect(...) -> list[PriceRecord]`.
- Produces: `AnthropicAnthropicCollector.collect(...) -> list[PriceRecord]`.
- Produces: `default_registry() -> CollectorRegistry`.

- [ ] **Step 1: Write failing collector tests**

Create `tests/fixtures/openai_pricing.html`:

```html
<html>
  <body>
    <table id="pricing">
      <tr><th>Model</th><th>Input</th><th>Output</th></tr>
      <tr><td>gpt-4.1</td><td>$2.00 / 1M tokens</td><td>$8.00 / 1M tokens</td></tr>
      <tr><td>gpt-4.1-mini</td><td>$0.40 / 1M tokens</td><td>$1.60 / 1M tokens</td></tr>
    </table>
  </body>
</html>
```

Create `tests/fixtures/anthropic_pricing.html`:

```html
<html>
  <body>
    <table id="pricing">
      <tr>
        <th>Model</th>
        <th>Input</th>
        <th>Output</th>
        <th>Cache write 5m</th>
        <th>Cache write 1h</th>
        <th>Cache read</th>
      </tr>
      <tr>
        <td>claude-sonnet-4-20250514</td>
        <td>$3 / MTok</td>
        <td>$15 / MTok</td>
        <td>$3.75 / MTok</td>
        <td>$6 / MTok</td>
        <td>$0.30 / MTok</td>
      </tr>
    </table>
  </body>
</html>
```

Create `tests/collectors/test_openai_openai.py`:

```python
from datetime import datetime
from pathlib import Path

from llm_pricing.collectors.openai_openai import OpenAIOpenAICollector
from llm_pricing.models import ChannelSource, RunContext


def test_openai_openai_collector_parses_fixture(monkeypatch) -> None:
    html = Path("tests/fixtures/openai_pricing.html").read_text(encoding="utf-8")
    monkeypatch.setattr("llm_pricing.collectors.openai_openai.fetch_text", lambda url, timeout_seconds: html)
    source = ChannelSource(
        vendor_name="OpenAI",
        default_currency="USD",
        channel_name="openai",
        website_url="https://platform.openai.com/docs/pricing",
        collector="openai_openai",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = OpenAIOpenAICollector().collect(source, context)

    assert [record.model_name for record in records] == ["gpt-4.1", "gpt-4.1-mini"]
    assert records[0].input_token_price == 2.0
    assert records[0].output_token_price == 8.0
    assert records[0].traffic_type == "standard"
```

Create `tests/collectors/test_anthropic_anthropic.py`:

```python
from datetime import datetime
from pathlib import Path

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.models import ChannelSource, RunContext


def test_anthropic_anthropic_collector_parses_cache_prices(monkeypatch) -> None:
    html = Path("tests/fixtures/anthropic_pricing.html").read_text(encoding="utf-8")
    monkeypatch.setattr("llm_pricing.collectors.anthropic_anthropic.fetch_text", lambda url, timeout_seconds: html)
    source = ChannelSource(
        vendor_name="Anthropic",
        default_currency="USD",
        channel_name="anthropic",
        website_url="https://docs.anthropic.com/en/docs/about-claude/pricing",
        collector="anthropic_anthropic",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = AnthropicAnthropicCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].model_name == "claude-sonnet-4-20250514"
    assert records[0].cache_creation_5m_price == 3.75
    assert records[0].cache_creation_1h_price == 6.0
    assert records[0].cache_read_price == 0.3
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/collectors/test_openai_openai.py tests/collectors/test_anthropic_anthropic.py -v
```

Expected: FAIL with `ModuleNotFoundError` for collector modules.

- [ ] **Step 3: Implement parser and brand channel collectors**

Create `src/llm_pricing/parsers/__init__.py`:

```python
from llm_pricing.parsers.money import parse_price_per_million

__all__ = ["parse_price_per_million"]
```

Create `src/llm_pricing/parsers/money.py`:

```python
from __future__ import annotations

import re


def parse_price_per_million(value: str) -> float:
    match = re.search(r"[-+]?\d+(?:\.\d+)?", value.replace(",", ""))
    if match is None:
        raise ValueError(f"cannot parse price from value: {value}")
    return float(match.group(0))
```

Create `src/llm_pricing/collectors/openai_openai.py`:

```python
from __future__ import annotations

from bs4 import BeautifulSoup

from llm_pricing.http import fetch_text
from llm_pricing.models import ChannelSource, PriceRecord, RunContext
from llm_pricing.parsers import parse_price_per_million


class OpenAIOpenAICollector:
    name = "openai_openai"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        rows = soup.select("table#pricing tr")[1:]
        records: list[PriceRecord] = []
        for row in rows:
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
            if len(cells) < 3:
                continue
            records.append(
                PriceRecord(
                    vendor_name=source.vendor_name,
                    channel_name=source.channel_name,
                    model_name=cells[0],
                    model_type="多模态",
                    bill_type="按输入输出tokens(百万)",
                    bill_condition="default",
                    traffic_type="standard",
                    input_token_price=parse_price_per_million(cells[1]),
                    output_token_price=parse_price_per_million(cells[2]),
                    currency=source.default_currency,
                    website_url=source.website_url,
                    effective_date=context.update_time.strftime("%Y-%m-%d"),
                    update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                    is_history=0,
                )
            )
        return records
```

Create `src/llm_pricing/collectors/anthropic_anthropic.py`:

```python
from __future__ import annotations

from bs4 import BeautifulSoup

from llm_pricing.http import fetch_text
from llm_pricing.models import ChannelSource, PriceRecord, RunContext
from llm_pricing.parsers import parse_price_per_million


class AnthropicAnthropicCollector:
    name = "anthropic_anthropic"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        soup = BeautifulSoup(html, "html.parser")
        rows = soup.select("table#pricing tr")[1:]
        records: list[PriceRecord] = []
        for row in rows:
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
            if len(cells) < 6:
                continue
            records.append(
                PriceRecord(
                    vendor_name=source.vendor_name,
                    channel_name=source.channel_name,
                    model_name=cells[0],
                    model_type="多模态",
                    bill_type="按输入输出tokens(百万)",
                    bill_condition="default",
                    traffic_type="standard",
                    input_token_price=parse_price_per_million(cells[1]),
                    output_token_price=parse_price_per_million(cells[2]),
                    cache_creation_5m_price=parse_price_per_million(cells[3]),
                    cache_creation_1h_price=parse_price_per_million(cells[4]),
                    cache_read_price=parse_price_per_million(cells[5]),
                    currency=source.default_currency,
                    website_url=source.website_url,
                    effective_date=context.update_time.strftime("%Y-%m-%d"),
                    update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                    is_history=0,
                )
            )
        return records
```

Modify `src/llm_pricing/collectors/registry.py`:

```python
from __future__ import annotations

from llm_pricing.collectors.anthropic_anthropic import AnthropicAnthropicCollector
from llm_pricing.collectors.base import Collector
from llm_pricing.collectors.openai_openai import OpenAIOpenAICollector


class CollectorRegistry:
    def __init__(self, collectors: dict[str, Collector]) -> None:
        self._collectors = collectors

    def get(self, name: str) -> Collector:
        try:
            return self._collectors[name]
        except KeyError as exc:
            raise KeyError(f"unknown collector: {name}") from exc


def default_registry() -> CollectorRegistry:
    collectors = [
        OpenAIOpenAICollector(),
        AnthropicAnthropicCollector(),
    ]
    return CollectorRegistry({collector.name: collector for collector in collectors})
```

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
pytest tests/collectors/test_openai_openai.py tests/collectors/test_anthropic_anthropic.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add src/llm_pricing/parsers src/llm_pricing/collectors tests/fixtures tests/collectors
git commit -m "feat: add brand channel collector examples"
```

---

### Task 7: CLI Collection Flow

**Files:**
- Modify: `src/llm_pricing/cli.py`
- Modify: `tests/test_cli.py`

**Interfaces:**
- Consumes: `load_sources`, `default_registry`, `validate_records`, `export_excel`.
- Produces: CLI command `llm-pricing collect --config configs/pricing_sources.yaml --output output/pricing.xlsx`.

- [ ] **Step 1: Write failing CLI flow test**

Modify `tests/test_cli.py`:

```python
from pathlib import Path

from typer.testing import CliRunner

from llm_pricing.cli import app


def test_cli_help_displays_collect_command() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "collect" in result.stdout


def test_collect_command_writes_excel(monkeypatch, tmp_path: Path) -> None:
    config_path = tmp_path / "pricing_sources.yaml"
    config_path.write_text(
        """
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
""",
        encoding="utf-8",
    )
    output_path = tmp_path / "pricing.xlsx"
    html = """
<html><body><table id="pricing">
  <tr><th>Model</th><th>Input</th><th>Output</th></tr>
  <tr><td>gpt-4.1</td><td>$2 / 1M tokens</td><td>$8 / 1M tokens</td></tr>
</table></body></html>
"""
    monkeypatch.setattr("llm_pricing.collectors.openai_openai.fetch_text", lambda url, timeout_seconds: html)

    runner = CliRunner()
    result = runner.invoke(
        app,
        ["collect", "--config", str(config_path), "--output", str(output_path)],
    )

    assert result.exit_code == 0
    assert output_path.exists()
    assert str(output_path) in result.stdout
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
pytest tests/test_cli.py::test_collect_command_writes_excel -v
```

Expected: FAIL because `collect` does not accept `--config` and `--output`.

- [ ] **Step 3: Wire CLI orchestration**

Modify `src/llm_pricing/cli.py`:

```python
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import typer

from llm_pricing.collectors.registry import default_registry
from llm_pricing.config import load_sources
from llm_pricing.export import export_excel
from llm_pricing.models import PriceRecord, RunContext
from llm_pricing.validate import validate_records

app = typer.Typer(help="Collect official LLM pricing and export Excel snapshots.")


@app.command()
def collect(
    config: Path = typer.Option(Path("configs/pricing_sources.yaml"), help="Pricing source config path."),
    output: Path | None = typer.Option(None, help="Excel output path."),
    only_vendor: str | None = typer.Option(None, help="Only collect one vendor."),
    only_channel: str | None = typer.Option(None, help="Only collect one channel."),
    fail_fast: bool = typer.Option(False, help="Stop immediately when one channel fails."),
) -> None:
    """Collect pricing records and export an Excel file."""
    run_time = datetime.now()
    output_path = output or Path("output") / f"llm_pricing_{run_time:%Y-%m-%d_%H%M%S}.xlsx"
    context = RunContext(update_time=run_time)
    registry = default_registry()
    records: list[PriceRecord] = []
    failures: list[str] = []

    sources = load_sources(config)
    for source in sources:
        if only_vendor is not None and source.vendor_name != only_vendor:
            continue
        if only_channel is not None and source.channel_name != only_channel:
            continue
        try:
            collector = registry.get(source.collector)
            records.extend(collector.collect(source, context))
        except Exception as exc:
            message = f"{source.vendor_name}/{source.channel_name}: {exc}"
            if fail_fast:
                raise typer.BadParameter(message) from exc
            failures.append(message)

    validated = validate_records(records)
    export_excel(validated, output_path)
    typer.echo(f"exported {len(validated)} records to {output_path}")

    if failures:
        for failure in failures:
            typer.echo(f"failed: {failure}", err=True)
        raise typer.Exit(code=1)
```

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
pytest tests/test_cli.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add src/llm_pricing/cli.py tests/test_cli.py
git commit -m "feat: wire collection cli"
```

---

### Task 8: Full Verification and Documentation

**Files:**
- Modify: `README.md`
- Modify: `docs/superpowers/specs/2026-06-23-llm-pricing-collector-design.md`

**Interfaces:**
- Consumes: all previous tasks.
- Produces: documented local run command and verified test suite.

- [ ] **Step 1: Update README with concrete usage**

Modify `README.md`:

````markdown
# LLMPricing

配置驱动的大模型官方价格采集工具。第一版不落库，运行后直接导出 Excel 快照。

## Install

```bash
python -m pip install -e ".[dev]"
```

## Collect

```bash
llm-pricing collect \
  --config configs/pricing_sources.yaml \
  --output output/llm_pricing.xlsx
```

## Config

品牌、渠道和官方价格网页维护在 `configs/pricing_sources.yaml`。

每个品牌的每个渠道必须配置独立 collector，例如：

```yaml
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai_openai
        enabled: true
```

## Output

Excel 工作表名为 `pricing`。`vendor_name` 和 `channel_name` 会按连续相同值纵向合并单元格。
````

- [ ] **Step 2: Run full test suite**

Run:

```bash
pytest -v
```

Expected: PASS.

- [ ] **Step 3: Run lint**

Run:

```bash
ruff check .
```

Expected: PASS.

- [ ] **Step 4: Run CLI against fixture-backed tests**

Run:

```bash
pytest tests/test_cli.py::test_collect_command_writes_excel -v
```

Expected: PASS and the test creates an Excel file in pytest temporary storage.

- [ ] **Step 5: Commit**

Run:

```bash
git add README.md docs/superpowers/specs/2026-06-23-llm-pricing-collector-design.md
git commit -m "docs: document pricing collector usage"
```

---

## Self-Review

Spec coverage:

- 不落库、直接导出 Excel：Task 4 和 Task 7 覆盖。
- 品牌、渠道和价格网页配置化：Task 3 覆盖。
- 每个品牌 + 渠道独立 collector：Task 3、Task 6 和全局约束覆盖。
- Excel 列顺序和合并单元格：Task 4 覆盖。
- 分页 API 从第一版实现分页：Task 5 覆盖。
- 必填字段、枚举和价格字段校验：Task 2 覆盖。
- CLI 执行入口：Task 1 和 Task 7 覆盖。

Red flag scan:

- 无未决事项。
- 无临时占位内容。
- 每个代码步骤都包含具体文件路径、代码或命令。

Type consistency:

- `PriceRecord`、`ChannelSource`、`RunContext` 在 Task 2 定义，并被 Task 3、Task 6、Task 7 复用。
- `Collector.collect(source, context) -> list[PriceRecord]` 在 Task 3 定义，并被 Task 6、Task 7 复用。
- `default_registry()` 在 Task 6 定义，并被 Task 7 复用。
