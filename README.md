# LLMPricing

配置驱动的大模型官方价格采集工具。第一版不落库，运行后直接导出 Excel 快照。

## Install

```bash
/opt/homebrew/bin/python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[dev]"
```

## Collect

```bash
.venv/bin/llm-pricing collect \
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
