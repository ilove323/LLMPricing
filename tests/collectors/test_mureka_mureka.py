from datetime import datetime

from llm_pricing.collectors.mureka_mureka import MurekaMurekaCollector
from llm_pricing.models import ChannelSource, RunContext


def test_mureka_collector_parses_music_api_prices(monkeypatch) -> None:
    html = """
<html><body>
Song Generation Mureka O1 $0.33 / song
BGM Generation Mureka BGM $0.12 / song
Soundtrack Mureka Soundtrack $0.10 / song
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.mureka_mureka.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Mureka",
        default_currency="USD",
        channel_name="mureka",
        website_url="https://platform.mureka.ai/pricing",
        collector="mureka_mureka",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = MurekaMurekaCollector().collect(source, context)

    song = next(record for record in records if record.model_name == "Mureka O1")
    assert song.model_type == "音乐"
    assert song.bill_type == "按音乐生成数量(首)"
    assert song.bill_condition == "Song Generation"
    assert song.music_count_price == 0.33
    assert song.currency == "USD"
