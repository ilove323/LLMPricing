from datetime import datetime

import pytest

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


def test_mureka_collector_parses_pricing_chunk_when_page_is_shell(monkeypatch) -> None:
    page_html = """
<html><body>
  <script type="module" src="/static/js/index.js"></script>
  <link rel="modulepreload" href="/static/js/components.js">
</body></html>
"""
    components_js = '"static/js/pricing-abc123.js"'
    pricing_js = """
ni=[
  {model:["V8","V9"],price:"$ 0.045/song",jobs:{concurrent:1},amount:"$ 30"},
  {model:["V7.6"],price:"$ 0.03/song",jobs:{concurrent:5},amount:"$ 1,000"}
],
ri=ni.map(((e,i)=>i<5?l(p({},e),{model:["O2",...e.model]}):e)),
ti=ni.slice(0,5).map((e=>({model:["V7.6","O2","V8","V9"],price:"$0.27/song",jobs:e.jobs,amount:e.amount}))),
ci=[
  {model:["V8","V9"],price:"$ 0.045/BGM",jobs:{concurrent:1},amount:"$ 30"}
],
pi=([{model:["V9"],price:"$ 0.1/song"}]);
const si=[
  {model:["Lyric model"],price:"$ 0.009/lyric"},
  {model:["Lyric model"],price:"$ 0.002/line of lyrics"}
],
vi=[{model:["Video Model"],price:"$ 0.10/video"}],
hi=[{model:["TTS Model"],price:"$ 4.9/Hour"}],
yi=[{model:["Analysis Model"],price:"$ 0.1/song"}],
Ti=[{model:["Transcribe Model"],price:"$ 0.2/song"}],
gi=[
  {model:["V7.6"],price:"$ 0.01/song",service:"pricing.extend_recongnition"},
  {model:["V7.6"],price:"$ 0.01/song",service:"pricing.extend_recongnition"},
  {model:["V7.6"],price:"$ 0.1/song",service:"pricing.extend_recongnition"}
],
xi=[
  {tableType:"lyrics_song",priceList:ri},
  {tableType:"prompt_song",priceList:ti},
  {tableType:"bgm",priceList:ci},
  {tableType:"soundtrack",priceList:pi},
  {tableType:"lyric",priceList:si},
  {tableType:"lyric_video",priceList:vi},
  {tableType:"tts",priceList:hi},
  {tableType:"extend",priceList:gi},
  {tableType:"describe_song",priceList:yi},
  {tableType:"music_transcription",priceList:Ti},
  {tableType:"download",priceList:[
    {model:["Audio Separation Model V3"],price:"$ 0.2/song"}
  ]}
]
"""

    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        if url.endswith("/pricing"):
            return page_html
        if url.endswith("/static/js/components.js"):
            return components_js
        if url.endswith("/static/js/pricing-abc123.js"):
            return pricing_js
        return ""

    monkeypatch.setattr(
        "llm_pricing.collectors.mureka_mureka.fetch_text",
        fake_fetch_text,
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

    by_condition = {(record.model_name, record.bill_condition): record for record in records}
    lyrics = by_condition[("O2", "Lyrics to song")]
    prompt = by_condition[("V7.6", "Prompt to song")]
    bgm = by_condition[("V8", "BGM Generation")]
    assert lyrics.music_count_price == 0.045
    assert prompt.music_count_price == 0.27
    assert bgm.music_count_price == 0.045
    assert by_condition[("V9", "Soundtrack")].music_count_price == 0.1
    assert ("Lyric model", "Soundtrack") not in by_condition
    lyric = next(record for record in records if record.bill_type == "按歌词生成数量(首)")
    assert lyric.call_count_price == 0.009
    lyric_line = next(record for record in records if record.bill_type == "按歌词生成数量(行)")
    assert lyric_line.call_count_price == 0.002
    video = next(record for record in records if record.bill_type == "按视频生成条数(条)")
    assert video.video_count_price == 0.1
    tts = next(record for record in records if record.bill_type == "按音频生成时长(时)")
    assert tts.audio_duration_price == 4.9
    recognition = [record for record in records if record.bill_condition == "Recognize Song"]
    assert len(recognition) == 1
    assert recognition[0].model_type == "音频"
    assert recognition[0].bill_type == "按音频处理数量(首)"
    assert recognition[0].call_count_price == 0.01
    processing = {
        record.model_name: record
        for record in records
        if record.bill_type == "按音频处理数量(首)"
    }
    assert processing["Analysis Model"].call_count_price == 0.1
    assert processing["Transcribe Model"].call_count_price == 0.2
    assert processing["Audio Separation Model V3"].call_count_price == 0.2
    model_names = {record.model_name for record in records}
    assert {"O2", "V7.6", "V8", "V9"}.issubset(model_names)
    assert not {"O2 V8 V9", "V7.6 O2 V8 V9", "V8 V9"} & model_names
    assert all("静态维护" not in record.bill_condition for record in records)


def test_mureka_collector_raises_when_official_page_has_no_prices(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.mureka_mureka.fetch_text",
        lambda url, timeout_seconds: (
            "<html><body><script src='/static/js/index.js'></script></body></html>"
        ),
    )
    source = ChannelSource(
        vendor_name="Mureka",
        default_currency="USD",
        channel_name="mureka",
        website_url="https://platform.mureka.ai/pricing",
        collector="mureka_mureka",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    with pytest.raises(RuntimeError, match="Mureka"):
        MurekaMurekaCollector().collect(source, context)
