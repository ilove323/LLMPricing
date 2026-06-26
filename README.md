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

默认按渠道并发采集，`--workers` 默认值为 `10`。如果要串行排查某个渠道问题，可以传
`--workers 1`。

如果要判断是否调价，传入上一份 Excel 快照：

```bash
.venv/bin/llm-pricing collect \
  --config configs/pricing_sources.yaml \
  --previous-excel output/old_llm_pricing.xlsx \
  --output output/new_llm_pricing.xlsx
```

不传 `--previous-excel` 时，本次导出的所有记录 `is_history` 都为 `0`。传入上一份
Excel 时，价格变化前的旧记录会以 `is_history=1` 保留，新价格记录为 `0`。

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
        currency: USD
        enabled: true
```

当前默认启用的官方渠道：

- OpenAI: `openai`, `azure`, `aws`
- Anthropic: `anthropic`, `aws`, `vertexai`
- Google: `vertexai`, `google`
- MiniMax: `minimax`
- GLM: `glm`
- Kimi: `kimi`
- DeepSeek: `deepseek`, `aws`
- Volcengine: `volcengine`
- Kling: `kling`
- Mureka: `mureka`
- Black Forest Labs: `bfl`
- Midjourney: `midjourney`

`channel_name` 是导出字段，按需求使用小写英文渠道名；`collector` 是内部采集器实现名，
两者不要求完全一致。

## Output

Excel 会生成 `summary` 和按计费方式拆分的工作表：

- `按输入输出tokens(百万)`
- `按视频生成时长(秒)`
- `按视频生成条数(条)`
- `按图片生成数量(张)`
- `按输入字符长度(万)`
- `按音频生成时长(分钟)`
- `按生成消耗积分(个)`
- `按音乐生成数量(首)`
- `按订阅价格(月)`

每个明细 sheet 内，每一行都会完整写入 `vendor_name` 和 `channel_name`，不合并单元格，
方便筛选和二次处理。
每个明细 sheet 第 1 行是字段名，第 2 行是字段说明，第 3 行开始是价格数据。
各明细 sheet 只输出该计费方式需要填写的价格字段，不打印无关价格列，也不重复打印
`bill_type` 列。

币种不做换算。品牌可配置 `default_currency`，渠道可用 `currency` 覆盖；官网价格是 USD
就导出 USD，是 CNY 就导出 CNY。
