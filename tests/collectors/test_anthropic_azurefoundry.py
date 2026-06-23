from datetime import datetime

from llm_pricing.collectors.anthropic_azurefoundry import AnthropicAzureFoundryCollector
from llm_pricing.models import ChannelSource, RunContext

ANTHROPIC_PRICING_HTML = """
<html><body>
  <table>
    <tr><th>Model</th><th>Input</th><th>Output</th></tr>
    <tr><td>Claude Sonnet 4.6</td><td>$3.00</td><td>$15.00</td></tr>
  </table>
</body></html>
"""

AZURE_FOUNDRY_HTML = """
<html><body><p>Claude in Microsoft Foundry uses Anthropic API pricing.</p></body></html>
"""


def test_anthropic_azure_foundry_uses_anthropic_pricing_values_with_azure_channel(
    monkeypatch,
) -> None:
    fetched_urls: list[str] = []

    def fake_fetch_text(url: str, timeout_seconds: float) -> str:
        fetched_urls.append(url)
        if url == "https://docs.anthropic.com/en/docs/about-claude/pricing":
            return ANTHROPIC_PRICING_HTML
        return AZURE_FOUNDRY_HTML

    monkeypatch.setattr(
        "llm_pricing.collectors.anthropic_anthropic.fetch_text",
        fake_fetch_text,
    )

    source = ChannelSource(
        vendor_name="Anthropic",
        default_currency="USD",
        channel_name="azure",
        website_url="https://platform.claude.com/docs/en/build-with-claude/claude-in-microsoft-foundry",
        collector="anthropic_azurefoundry",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))
    records = AnthropicAzureFoundryCollector().collect(source, context)

    assert fetched_urls == ["https://docs.anthropic.com/en/docs/about-claude/pricing"]
    assert len(records) == 1
    assert records[0].channel_name == "azure"
    assert records[0].website_url == source.website_url
    assert records[0].model_name == "Claude Sonnet 4.6"
    assert records[0].input_token_price == 3.0
    assert records[0].output_token_price == 15.0
