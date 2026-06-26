from datetime import datetime

from llm_pricing.collectors.black_forest_labs_bfl import BlackForestLabsBFLCollector
from llm_pricing.models import ChannelSource, RunContext


def test_black_forest_labs_collector_parses_flux_image_prices(monkeypatch) -> None:
    html = """
<html><body>
<a href="https://docs.bfl.ai/flux_2/flux2_overview">FLUX.2 [max]</a>
<span>$0.07</span>
<a href="https://docs.bfl.ai/flux_2/flux2_overview">FLUX.2 [pro]</a>
<span>$0.04</span>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.black_forest_labs_bfl.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="Black Forest Labs",
        default_currency="USD",
        channel_name="bfl",
        website_url="https://bfl.ai/pricing",
        collector="black_forest_labs_bfl",
    )
    context = RunContext(update_time=datetime(2026, 6, 24, 9, 0, 0))

    records = BlackForestLabsBFLCollector().collect(source, context)

    by_model = {record.model_name: record for record in records}
    assert by_model["FLUX.2 [max]"].model_type == "生图"
    assert by_model["FLUX.2 [max]"].bill_type == "按图片生成数量(张)"
    assert by_model["FLUX.2 [max]"].image_gen_price == 0.07
    assert by_model["FLUX.2 [pro]"].image_gen_price == 0.04
