from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

from llm_pricing.collectors.common import parse_price, token_record
from llm_pricing.http import fetch_text
from llm_pricing.models import PRICE_VALUE_FIELDS, ChannelSource, PriceRecord, RunContext

PROVIDERS = "字节跳动|深度求索|月之暗面|智谱AI"

TOKEN_ROW_PATTERN = re.compile(
    rf"(?:{PROVIDERS})\s+"
    r"(?P<model>.+?)\s+"
    r"(?P<condition>输入长度[\[\(][^\s]+|[0-9]+[kKmM]|[-—])\s+"
    r"(?P<service>批量推理（输入）|批量推理（输出）|推理（输入）|推理（输出）|推理服务)\s+"
    r"(?P<price>\d+(?:\.\d+)?)"
)
VISUAL_ROW_PATTERN = re.compile(
    rf"(?:{PROVIDERS})\s+"
    r"(?P<model>Doubao-[^\s]+(?:（[^）]+）)?)\s+"
    r"(?P<price>\d+(?:\.\d+)?)\s+"
    r"(?P<unit>千tokens|次)"
)
CHAR_ROW_PATTERN = re.compile(
    rf"(?:{PROVIDERS})\s+"
    r"(?P<model>[^\s]+大模型)\s+"
    r"推理服务\s+"
    r"(?P<price>\d+(?:\.\d+)?)\s+"
)


class VolcengineVolcengineCollector:
    name = "volcengine_volcengine"

    def collect(self, source: ChannelSource, context: RunContext) -> list[PriceRecord]:
        html = fetch_text(source.website_url, context.timeout_seconds)
        records = _parse_records(_visible_text(html), source, context)
        if not records and "ark_bd" in html:
            rendered_html = _render_with_chrome(source.website_url, context.timeout_seconds)
            records = _parse_records(_visible_text(rendered_html), source, context)
        return [record for record in records if _has_price(record)]


def _visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    return " ".join(soup.get_text(" ", strip=True).split())


def _parse_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    token_records = _token_records(text, source, context)
    return [
        *token_records,
        *_visual_records(text, source, context),
        *_char_records(text, source, context),
    ]


def _token_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    grouped: dict[tuple[str, str, str], dict[str, float | str]] = {}
    for match in TOKEN_ROW_PATTERN.finditer(text):
        model_name = _base_model_name(match.group("model"))
        condition = _condition(match.group("condition"))
        service = match.group("service")
        traffic_type = "batch" if "批量" in service else "standard"
        key = (model_name, condition, traffic_type)
        grouped.setdefault(
            key,
            {
                "model_name": model_name,
                "condition": condition,
                "traffic_type": traffic_type,
            },
        )
        price = _per_million_price(match.group("price"))
        if "输出" in service:
            grouped[key]["output_token_price"] = price
        else:
            grouped[key]["input_token_price"] = price

    return [
        token_record(
            source,
            context,
            model_name=str(row["model_name"]),
            model_type=_model_type(str(row["model_name"])),
            bill_condition=str(row["condition"]),
            traffic_type=str(row["traffic_type"]),
            input_token_price=_optional_float(row.get("input_token_price")),
            output_token_price=_optional_float(row.get("output_token_price")),
        )
        for row in grouped.values()
    ]


def _visual_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "视觉大模型", "语音大模型")
    records: list[PriceRecord] = []
    for match in VISUAL_ROW_PATTERN.finditer(segment):
        model_name = match.group("model")
        price = _per_million_price(match.group("price"))
        records.append(
            token_record(
                source,
                context,
                model_name=model_name,
                model_type=_model_type(model_name),
                bill_condition="default",
                output_token_price=price,
            )
        )
    return records


def _char_records(
    text: str,
    source: ChannelSource,
    context: RunContext,
) -> list[PriceRecord]:
    segment = _between(text, "语音大模型", "向量模型")
    records: list[PriceRecord] = []
    for match in CHAR_ROW_PATTERN.finditer(segment):
        price = parse_price(match.group("price"))
        if price is not None:
            records.append(
                PriceRecord(
                    vendor_name=source.vendor_name,
                    channel_name=source.channel_name,
                    model_name=match.group("model"),
                    model_type="音频",
                    bill_type="按输入字符长度(万)",
                    bill_condition="default",
                    traffic_type="standard",
                    char_input_price=price,
                    currency=source.default_currency,
                    website_url=source.website_url,
                    effective_date=context.update_time.strftime("%Y-%m-%d"),
                    update_time=context.update_time.strftime("%Y-%m-%d %H:%M:%S"),
                    is_history=0,
                )
            )
    return records


def _render_with_chrome(url: str, timeout_seconds: float) -> str:
    chrome = _chrome_path()
    if chrome is None:
        return ""
    with tempfile.TemporaryDirectory(prefix="llmpricing-chrome-") as user_data_dir:
        try:
            completed = subprocess.run(
                [
                    chrome,
                    "--headless=new",
                    "--disable-background-networking",
                    "--disable-component-update",
                    "--disable-extensions",
                    "--disable-features=MediaRouter",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                "--disable-sync",
                "--no-first-run",
                f"--user-data-dir={user_data_dir}",
                "--virtual-time-budget=45000",
                "--dump-dom",
                url,
            ],
                check=False,
                capture_output=True,
                text=True,
                timeout=max(timeout_seconds + 100, 130),
            )
        except subprocess.TimeoutExpired as error:
            return _output_to_text(error.stdout or error.output)
    return completed.stdout


def _output_to_text(value: bytes | str | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="ignore")
    return value or ""


def _chrome_path() -> str | None:
    for command in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "chrome",
    ):
        path = shutil.which(command)
        if path:
            return path
    for path in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ):
        if Path(path).exists():
            return path
    return None


def _base_model_name(value: str) -> str:
    value = re.sub(r"（(?:\d+[kKmM]?|输入长度[^）]+)?(?:批量)?(?:输入|输出)）$", "", value)
    value = re.sub(
        r"\((?:\d+[kKmM]?|input_length[^)]+)?(?:批量|batch)?(?:输入|输出|input|output)\)$",
        "",
        value,
    )
    return value.strip()


def _condition(value: str) -> str:
    if value in {"-", "—"}:
        return "default"
    match = re.match(r"输入长度([\[\(])(\d+),(\d+)([\]\)])", value)
    if match:
        left_op = ">=" if match.group(1) == "[" else ">"
        right_op = "<=" if match.group(4) == "]" else "<"
        return f"输入tokens{left_op}{match.group(2)}且{right_op}{match.group(3)}k"
    return f"输入tokens<={value.lower()}"


def _per_million_price(value: str) -> float | None:
    price = parse_price(value)
    return price * 1000 if price is not None else None


def _model_type(model_name: str) -> str:
    lower = model_name.lower()
    if "seedance" in lower:
        return "视频"
    if "seedream" in lower or "seededit" in lower:
        return "生图"
    if "embedding" in lower or "向量" in model_name:
        return "生文"
    if "语音" in model_name or "audio" in lower:
        return "音频"
    return "多模态"


def _between(text: str, start_marker: str, end_marker: str) -> str:
    start = text.find(start_marker)
    if start < 0:
        return ""
    end = text.find(end_marker, start + len(start_marker))
    return text[start:end] if end >= 0 else text[start:]


def _optional_float(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _has_price(record: PriceRecord) -> bool:
    return any(getattr(record, field_name) is not None for field_name in PRICE_VALUE_FIELDS)
