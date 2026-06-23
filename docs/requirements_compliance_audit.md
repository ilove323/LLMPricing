# 大模型官方价格采集需求符合性检查

检查依据：`大模型官方价格采集需求.docx`。

## 已符合或本次已修复

- 一行一价：同一模型不同渠道、不同 `traffic_type`、不同阶梯分别输出一行。
- 按需填写：Excel 按 `bill_type` 拆分工作表，每个工作表只输出该计费方式需要的价格字段。
- `bill_type`：明细工作表名已经表达计费方式，明细表内不再重复输出 `bill_type` 列；读取上一份 Excel 时从工作表名还原。
- 历史版本：支持 `--previous-excel`，价格变化时旧行 `is_history=1`，新行 `is_history=0`；不传上一份 Excel 时全部为当前价。
- 渠道命名：导出的 `channel_name` 使用小写英文渠道名，例如 `openai`、`anthropic`、`azure`、`aws`、`aistudio`、`minimax`。
- 渠道与采集器解耦：`channel_name` 是导出字段，`collector` 是内部实现名；例如导出 `aws`，内部可用 `openai_awsbedrock`。
- 货币单位：不做汇率换算。配置支持品牌默认币种，也支持渠道级 `currency` 覆盖。
- Excel 格式：字段名第 1 行，字段说明第 2 行，数据从第 3 行开始；列宽按内容估算，长字段自动换行。

## 与 Word 需求的用户覆盖说明

- Word 中 `按音频生成时长(时)` 写的是小时；用户后续明确要求“音频官网上是分钟就分钟，不要转换”，所以当前实现使用 `按音频生成时长(分钟)`，这是用户后续要求覆盖 Word 原文。
- Word 的覆盖品牌包括 Gemini、Claude、GPT、Veo、Doubao、Kling、GLM、Kimi、MiniMax 等。当前实现已覆盖 OpenAI、Anthropic、Google、MiniMax、DeepSeek、BytePlus；Doubao/火山引擎中文 CNY、Kling、GLM、Kimi 仍需要新增 collector。

## 渠道价格页核对

| 品牌 | 渠道 | 当前配置 URL | 状态 |
| --- | --- | --- | --- |
| OpenAI | openai | `https://platform.openai.com/docs/pricing` | 官方直连定价页 |
| OpenAI | azure | `https://azure.microsoft.com/en-us/pricing/details/azure-openai/` | Azure 自己的 OpenAI 定价页 |
| OpenAI | aws | `https://aws.amazon.com/bedrock/pricing/` | AWS Bedrock 自己的定价页 |
| Anthropic | anthropic | `https://docs.anthropic.com/en/docs/about-claude/pricing` | 官方直连定价页 |
| Anthropic | aws | `https://aws.amazon.com/bedrock/pricing/` | AWS Bedrock 自己的定价页 |
| Anthropic | azure | `https://platform.claude.com/docs/en/build-with-claude/claude-in-microsoft-foundry` | 已保留但默认禁用；这是 Microsoft Foundry 接入/计费说明，不是可解析价目表，需人工确认 Azure 具体价格页 |
| Google | aistudio | `https://ai.google.dev/gemini-api/docs/pricing` | 官方定价页 |
| MiniMax | minimax | `https://platform.minimax.io/docs/guides/pricing-paygo` | 按量付费定价页 |
| MiniMax | minimax | `https://platform.minimax.io/docs/guides/pricing-token-plan` | 同一官方渠道下的 Token Plan / Credits 页面，不作为独立 channel_name |
| DeepSeek | deepseek | `https://api-docs.deepseek.com/quick_start/pricing` | 官方定价页 |
| DeepSeek | aws | `https://aws.amazon.com/bedrock/pricing/` | AWS Bedrock 自己的定价页 |
| BytePlus | modelark | `https://docs.byteplus.com/en/docs/ModelArk/1544106` | BytePlus 英文 ModelArk USD 定价页；不能等同火山引擎中文 CNY 官网价 |

## 需要人工确认或后续补采

- Anthropic / Azure：当前没有使用 Anthropic 官方定价页伪造 Azure 价格；候选 Foundry 页面已默认禁用，需确认 Azure 是否有可公开解析的 Claude 价目表。
- 火山引擎中文 CNY：中文火山方舟价格页 `https://www.volcengine.com/docs/82379/1544106` 是前端渲染文档中心，普通 HTTP 只能拿到页面壳；需要新增浏览器渲染采集器或找到文档内容 API。
- Vertex AI：Word 举例包含 `vertexai`，当前尚未配置 Anthropic/Gemini 的 Vertex AI 渠道价格页。
- Kimi、GLM、Kling、Doubao：当前尚未实现对应 collector。
