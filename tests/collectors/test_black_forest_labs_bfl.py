import json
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


def test_black_forest_labs_collector_preserves_image_and_megapixel_units(
    monkeypatch,
) -> None:
    structured = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Product",
                "name": "FLUX.2 [max]",
                "category": "AI Image Generation Model",
                "offers": {
                    "priceCurrency": "USD",
                    "priceSpecification": [
                        {
                            "@type": "UnitPriceSpecification",
                            "name": "First megapixel",
                            "price": 0.07,
                            "unitText": "megapixel",
                        },
                        {
                            "@type": "UnitPriceSpecification",
                            "name": "Additional megapixels",
                            "price": 0.03,
                            "unitText": "megapixel",
                        },
                    ],
                },
            },
            {
                "@type": "Product",
                "name": "FLUX.1 Kontext [pro]",
                "category": "AI Image Generation Model",
                "offers": {
                    "priceCurrency": "USD",
                    "priceSpecification": {
                        "@type": "UnitPriceSpecification",
                        "price": 0.04,
                        "unitText": "image",
                    },
                },
            },
        ],
    }
    pricing_card = {
        "apiEndpoint": "/v1/flux-2-max",
        "description": [
            {"text": "Reference image(s): We charge per megapixel."}
        ],
        "inputMpPrice": 3,
        "title": [{"children": [{"text": "FLUX.2 [max]"}]}],
    }
    html = (
        '<html><body><script type="application/ld+json">'
        + json.dumps(structured)
        + "</script><script>self.__next_f.push([1,"
        + json.dumps(json.dumps(pricing_card))
        + "])</script></body></html>"
    )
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

    records = BlackForestLabsBFLCollector().collect(
        source,
        RunContext(update_time=datetime(2026, 7, 10, 9, 0, 0)),
    )
    by_key = {(record.model_name, record.bill_condition): record for record in records}

    first = by_key[("FLUX.2 [max]", "生成图片的第1个megapixel")]
    additional = by_key[("FLUX.2 [max]", "生成图片第2个及以后每个megapixel")]
    reference = by_key[("FLUX.2 [max]", "参考图片每个megapixel")]
    flat = by_key[("FLUX.1 Kontext [pro]", "default")]
    assert first.bill_type == "按图片像素数量(百万像素)"
    assert first.image_megapixel_price == 0.07
    assert additional.image_megapixel_price == 0.03
    assert reference.image_megapixel_price == 0.03
    assert flat.bill_type == "按图片生成数量(张)"
    assert flat.image_gen_price == 0.04
