from datetime import datetime

from llm_pricing.collectors.byteplus_modelark import BytePlusModelArkCollector
from llm_pricing.models import ChannelSource, RunContext


def test_byteplus_modelark_collector_parses_token_video_and_image_tables(monkeypatch) -> None:
    html = "\n".join(
        [
            "Large language models",
            "|**Model ID** |**Pricing tiers** |**Input (non\\-audio)** |"
            "**Input (audio)** |**Cache\\-storage** |**Cache\\-hit input (non\\-audio)** |"
            "**Cache\\-hit input (audio)** |**Output** |",
            "|---|---|---|---|---|---|---|---|",
            "|seed\\-2\\-0\\-lite\\-260428 |Prompt length [0, 128] |0.25 |"
            "3.75 |0.0083 |0.05 |0.75 |2.00 |",
            "||Prompt length (128, 256] |0.50 |7.50 |0.0083 |0.10 |1.50 |4.00 |",
            "",
            "Batch inference",
            "|**Model ID** |**Pricing tiers** |**Input** |**Cache\\-hit input** |**Output** |",
            "|---|---|---|---|---|",
            "|deepseek\\-v4\\-flash\\-260425 |\\- |0.07 |0.028 |0.14 |",
            "",
            "Video generation models",
            "|**Model ID** |**Online inference** |**Offline inference** |",
            "|---|---|---|",
            "|seedance\\-1\\-0\\-pro\\-250528 |2.5 |1.25 |",
            "",
            "Image generation models",
            "|**Model ID** |**Price (USD / image)** |",
            "|---|---|",
            "|seedream\\-4\\-0\\-250828 |0.03 |",
        ]
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.byteplus_modelark.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="BytePlus",
        default_currency="USD",
        channel_name="modelark",
        website_url="https://docs.byteplus.com/en/docs/ModelArk/1544106",
        collector="byteplus_modelark",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = BytePlusModelArkCollector().collect(source, context)

    token = next(record for record in records if record.model_name == "seed-2-0-lite-260428")
    continuation = next(
        record for record in records if record.bill_condition == "prompt_length_128_256"
    )
    batch = next(record for record in records if record.model_name == "deepseek-v4-flash-260425")
    video = next(record for record in records if record.model_name == "seedance-1-0-pro-250528")
    image = next(record for record in records if record.model_name == "seedream-4-0-250828")
    assert token.input_token_price == 0.25
    assert token.cache_read_price == 0.05
    assert token.input_audio_price == 3.75
    assert token.output_token_price == 2.0
    assert continuation.model_name == "seed-2-0-lite-260428"
    assert continuation.input_token_price == 0.5
    assert batch.traffic_type == "batch"
    assert batch.input_token_price == 0.07
    assert video.bill_type == "按视频生成条数(条)"
    assert video.video_count_price == 2.5
    assert image.bill_type == "按图片生成数量(张)"
    assert image.image_gen_price == 0.03


def test_byteplus_modelark_collector_handles_escaped_newlines(monkeypatch) -> None:
    html = (
        r"|**Model ID** |**Pricing tiers** |**Input** |**Cache\-hit input** |**Output** |"
        r"\n|---|---|---|---|---|"
        r"\n|deepseek\-v4\-flash\-260425 |\- |0.07 |0.028 |0.14 |"
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.byteplus_modelark.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="BytePlus",
        default_currency="USD",
        channel_name="modelark",
        website_url="https://docs.byteplus.com/en/docs/ModelArk/1544106",
        collector="byteplus_modelark",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = BytePlusModelArkCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].model_name == "deepseek-v4-flash-260425"
    assert records[0].input_token_price == 0.07


def test_byteplus_modelark_collector_handles_header_units(monkeypatch) -> None:
    html = "\n".join(
        [
            "|**Model ID** |**Pricing tiers (K tokens)** |"
            "**Input (non\\-audio) (USD / M tokens)** |"
            "**Cache\\-hit input (non\\-audio) (USD / M tokens)** |"
            "**Output (USD / M tokens)** |",
            "|---|---|---|---|---|",
            "|seed\\-1\\-6 |\\- |0.25 |0.05 |2.00 |",
        ]
    )
    monkeypatch.setattr(
        "llm_pricing.collectors.byteplus_modelark.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="BytePlus",
        default_currency="USD",
        channel_name="modelark",
        website_url="https://docs.byteplus.com/en/docs/ModelArk/1544106",
        collector="byteplus_modelark",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = BytePlusModelArkCollector().collect(source, context)

    assert len(records) == 1
    assert records[0].input_token_price == 0.25
    assert records[0].cache_read_price == 0.05
    assert records[0].output_token_price == 2.0
