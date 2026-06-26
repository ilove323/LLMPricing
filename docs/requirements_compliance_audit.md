# 大模型官方价格采集需求符合性检查

检查依据：`大模型官方价格采集需求.docx`。

## 已符合或本次已修复

- 一行一价：同一模型不同渠道、不同 `traffic_type`、不同阶梯分别输出一行。
- 按需填写：Excel 按 `bill_type` 拆分工作表，每个工作表只输出该计费方式需要的价格字段。
- `bill_type`：明细工作表名已经表达计费方式，明细表内不再重复输出 `bill_type` 列；读取上一份 Excel 时从工作表名还原。
- 历史版本：支持 `--previous-excel`，价格变化时旧行 `is_history=1`，新行 `is_history=0`；不传上一份 Excel 时全部为当前价。
- 渠道命名：导出的 `channel_name` 使用小写英文渠道名，例如 `openai`、`anthropic`、`azure`、`aws`、`vertexai`、`google`、`minimax`、`glm`、`kimi`、`volcengine`、`kling`。
- 渠道与采集器解耦：`channel_name` 是导出字段，`collector` 是内部实现名；例如导出 `aws`，内部可用 `openai_awsbedrock`。
- 货币单位：不做汇率换算。配置支持品牌默认币种，也支持渠道级 `currency` 覆盖。
- Excel 格式：字段名第 1 行，字段说明第 2 行，数据从第 3 行开始；列宽按内容估算，长字段自动换行；品牌和渠道不再合并单元格，每行都填充完整值，便于筛选。

## 与 Word 需求的用户覆盖说明

- Word 中 `按音频生成时长(时)` 写的是小时；用户后续明确要求“音频官网上是分钟就分钟，不要转换”，所以当前实现使用 `按音频生成时长(分钟)`，这是用户后续要求覆盖 Word 原文。
- Word 的覆盖品牌包括 Gemini、Claude、GPT、Veo、Doubao、Kling、GLM、Kimi、MiniMax 等。当前实现已覆盖 OpenAI、Anthropic、Google、Volcengine、GLM、Kimi、MiniMax、DeepSeek、Kling、Mureka、Black Forest Labs/FLUX、Midjourney。

## 渠道价格页核对

| 品牌 | 渠道 | 当前配置 URL | 状态 |
| --- | --- | --- | --- |
| OpenAI | openai | `https://platform.openai.com/docs/pricing` | 官方直连定价页 |
| OpenAI | azure | `https://azure.microsoft.com/en-us/pricing/details/azure-openai/` | Azure 自己的 OpenAI 定价页 |
| OpenAI | aws | `https://aws.amazon.com/bedrock/pricing/` | AWS Bedrock 自己的定价页 |
| Anthropic | anthropic | `https://docs.anthropic.com/en/docs/about-claude/pricing` | 官方直连定价页 |
| Anthropic | aws | `https://aws.amazon.com/bedrock/pricing/` | AWS Bedrock 自己的定价页；collector 会解析 AWS 定价组件中的完整 Anthropic 模型表，而不只读首个静态表 |
| Anthropic | vertexai | `https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn#claude-models` | Google Cloud Agent Platform / Vertex AI 上 Claude 模型的官方定价页 |
| Google | vertexai | `https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn` | Google Cloud Agent Platform / Vertex AI 上 Gemini 模型的官方定价页 |
| Google | google | `https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn` | Google Gemini API 官方定价页，仅采集 Google/Gemini 模型 |
| GLM | glm | `https://open.bigmodel.cn/pricing` | 智谱开放平台中文定价页，价格为 CNY/元 |
| Kimi | kimi | `https://platform.kimi.com/docs/pricing/chat` | Kimi API Platform 官方模型价格页，采集 CNY 价格 |
| MiniMax | minimax | `https://platform.minimaxi.com/docs/guides/pricing-paygo` | MiniMax 按量付费定价页，采集 CNY 价格 |
| DeepSeek | deepseek | `https://api-docs.deepseek.com/zh-cn/quick_start/pricing` | 中文官方定价页，价格为 CNY/元 |
| DeepSeek | aws | `https://aws.amazon.com/bedrock/pricing/` | AWS Bedrock 自己的定价页 |
| Volcengine | volcengine | `https://www.volcengine.com/pricing?tab=1&_vtm_=a441938.b105878.0_0.0_0.0.902_7636642794975266345&product=ark_bd` | 火山引擎中文定价页，价格为 CNY/元 |
| Kling | kling | `https://kling.ai/dev/pricing` | Kling API 定价页；页面展示积分时同时给出人民币等价，collector 输出 CNY |
| Mureka | mureka | `https://platform.mureka.ai/pricing` | Mureka 官方音乐生成 API 定价页 |
| Black Forest Labs | bfl | `https://bfl.ai/pricing` | Black Forest Labs 官方 FLUX API 定价页 |
| Midjourney | midjourney | `https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans` | Midjourney 官方套餐对比页；当前按月订阅价输出；本机直连该 Zendesk 域名可能超时，collector 会先解析官网页面，解析不到时使用官方套餐月费兜底 |

## 需要人工确认或后续补采

- Anthropic / Azure：已从默认配置删除；如后续确认 Azure 存在公开独立价目表，再重新作为 `Anthropic/azure` 渠道接入。
- 火山引擎中文 CNY：已接入 `Volcengine/volcengine`，collector 会读取火山引擎 pricing 页；普通 HTTP 拿不到最终价格表时，会使用本机 Chrome headless 渲染后解析。
- Google Cloud / Vertex AI：Anthropic Claude 已作为 `Anthropic/vertexai` 采集；Gemini 已作为 `Google/vertexai` 采集。两个渠道使用同一 Google Cloud 官方价格页，但由不同品牌 collector 分别解析。
- Doubao：已通过 `Volcengine/volcengine` 采集火山引擎 pricing 页中的模型。
- FLUX：判定为 Black Forest Labs 的模型系列，配置为品牌 `Black Forest Labs`、渠道 `bfl`。
- Mureka、Kling、Midjourney：当前均按“品牌也是官方渠道”的方式接入。
- Midjourney：官方公开页主要是订阅套餐，不是按图片 API 单价；当前使用 `按订阅价格(月)` 工作表表达。
