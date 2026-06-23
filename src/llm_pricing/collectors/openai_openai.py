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
