from datetime import datetime

from llm_pricing.collectors.kling_kling import KlingKlingCollector
from llm_pricing.models import ChannelSource, RunContext


def test_kling_collector_parses_cny_api_prices_from_embedded_json(monkeypatch) -> None:
    html = """
<html><body><script>
{"title":"Image Generation API","data":[
{"capabilities":["文生图","图生图"],"model":"kling-v2-1","points":["4","8"],"prices":["¥0.1","¥0.2"],"specs":["1k","2k"]}
]}
{"title":"Video Generation API","data":[
{"function":["无音频","有音频"],"model":"kling-v3","p720":["0.6积分(¥0.084)/秒","0.9积分(¥0.126)/秒"],"p1080":["0.8积分(¥0.112)/秒","1.2积分(¥0.168)/秒"],"p4k":["3.0积分(¥0.42)/秒","3.0积分(¥0.42)/秒"],"spec":"秒计费"}
]}
</script></body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.kling_kling.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Kling",
        default_currency="CNY",
        channel_name="kling",
        website_url="https://kling.ai/dev/pricing",
        collector="kling_kling",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = KlingKlingCollector().collect(source, context)

    image = next(record for record in records if record.model_name == "kling-v2-1 1k 文生图")
    video = next(
        record
        for record in records
        if record.model_name == "kling-v3 720p 无音频"
    )
    assert image.model_type == "生图"
    assert image.image_gen_price == 0.1
    assert image.currency == "CNY"
    assert video.model_type == "视频"
    assert video.bill_type == "按视频生成时长(秒)"
    assert video.video_duration_price == 0.084
    assert video.bill_condition == "720p; 无音频"
