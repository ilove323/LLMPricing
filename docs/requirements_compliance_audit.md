# 大模型官方价格采集需求符合性审计

审计日期：2026-07-14。

审计依据：

- `大模型官方价格采集需求.docx`
- `大模型官方价格数据POC.xlsx`
- 用户在实施阶段确认的覆盖规则
- 当前代码、配置和真实生成的 `output/llm_pricing.xlsx`

## 1. 审计结论

当前设计、代码和最终 Excel 已覆盖可由采集程序实现的全部需求：配置化价格源、品牌/渠道级
collector、19 个品牌渠道组合、并发全量采集、单文件模型家族宽表、来源币种和单位、历史
版本、Linux 定时运行、失败保护、记录校验及 Excel 格式均已实现并验证。

POC 中有两项不能由一次价格采集诚实计算：`运维修复时长` 需要真实故障记录，`种子抽样`
结果由采购方核验。程序保留这两项但不伪造统计值；同时在 `样本示例` 输出 Gemini 系列全部
渠道计费记录供采购方抽样。这是对原始语义的正确实现，不是漏采。

## 2. 最新真实采集结果

执行命令：

```bash
.venv/bin/llm-pricing collect \
  --config configs/pricing_sources.yaml \
  --output /tmp/llm_pricing-final-july14.xlsx \
  --workers 10
```

结果：

| 项目 | 结果 |
| --- | ---: |
| 配置的品牌/渠道组合 | 19 |
| 成功品牌/渠道组合 | 19 |
| 价格记录 | 1142 |
| 去重模型名 | 358 |
| 厂商 | 13 |
| 去重渠道名 | 15 |
| USD 记录 | 831 |
| CNY 记录 | 311 |
| `standard` | 841 |
| `batch` | 186 |
| `priority` | 62 |
| `flex` | 53 |
| 工作表 | 26 |
| 核心字段非空率 | 100.00% |

19 个渠道全部返回非空价格记录，命令退出码为 `0`。最终文件由经过记录审计的临时文件原子
替换，SHA-256 为：

```text
4195cf8bc720dcfb8895fe31a88ca261dc0df9de683ca1fbc452b03f39f8c98f
```

## 3. 需求逐项核验

| 需求 | 实现证据 | 状态 |
| --- | --- | --- |
| 不落库，查询后直接 Excel | CLI 在内存中合并和校验，直接调用 Excel 导出器；项目无数据库依赖 | 符合 |
| 品牌、渠道、价格页配置化 | `configs/pricing_sources.yaml` 同时保存主定价页和补充页 | 符合 |
| 每个品牌的每个渠道独立 collector | 19 个配置组合对应 registry 中 19 个品牌/渠道 collector | 符合 |
| 国内外主流模型覆盖 | GPT、Claude、Gemini、Veo、Doubao、Kling、GLM、Kimi、MiniMax，并扩展 DeepSeek、Llama、FLUX、Mureka、Midjourney | 符合 |
| 同模型不同渠道分行 | 价格身份包含 `vendor_name/channel_name`，AWS、Azure、Vertex AI、官网分别输出 | 符合 |
| 不同阶梯/流量分行 | 身份包含 `bill_condition/traffic_type`；区域、上下文、部署类型均保留 | 符合 |
| 一行一价 | 活跃价格身份重复直接校验失败 | 符合 |
| 不适用价格字段为空 | 校验器拒绝 `bill_type` 以外的价格字段；Excel 保持空单元格 | 符合 |
| 来源币种，不换汇 | 仅 USD/CNY；官网直连国内渠道为 CNY，AWS 等海外渠道保留 USD | 符合 |
| 来源单位，不擅自换算 | 音频分钟/小时、音乐 30 秒、图片百万像素分别建模 | 符合 |
| 人类可读计费条件 | 输出 `输入tokens>=32000`、`部署类型: Global`、`720p` 等表达 | 符合 |
| traffic 类型 | 支持 standard/priority/batch/flex，只记录官网明确档位和价格 | 符合 |
| 调价历史 | `--previous-excel` 将旧价写 1、新价写 0；无上一份时全部为 0 | 符合 |
| T+1 自动全量 | systemd timer 每天四次运行，停机后补跑 | 符合 |
| 新模型/调价自动跟踪 | 每轮全量请求官方来源，最长一个定时周期重新发现 | 符合 |
| 一个 Excel 多工作表 | 固定元数据页、全量页和每个模型家族页均在同一文件 | 符合 |
| 每个家族统一宽表 | 所有明细页 31 列，不适用列留空 | 符合 |
| 不合并、每行有品牌渠道 | 26 个工作表均无合并单元格；每条明细完整填值 | 符合 |
| 字段说明和内容适配 | 第 3 行字段说明、自动换行、宽度上限、冻结和筛选均通过检查 | 符合 |
| Linux 终端运行 | 生产源代码、依赖和脚本没有浏览器调用 | 符合 |
| 并发采集 | `ThreadPoolExecutor`，默认 `workers=10` | 符合 |
| 渠道失败不输出伪完整结果 | 默认任一失败即退出且不导出；生产脚本只在成功后原子替换 | 符合 |
| 分页 API 不漏页 | API collector 依据官方游标/组件列表循环并有终止保护 | 符合 |

## 4. Excel 契约核验

### 4.1 工作表

最终文件包含 4 个固定页和 22 个家族页：

```text
数据POC方案、核心字段、样本示例、全量数据、
GPT系列、claude系列、computer-use系列、deepseek系列、doubao系列、flux系列、
gemini系列、gemma系列、glm系列、gpt-image系列、hailuo系列、imagen系列、
kimi系列、kling系列、llama系列、lyria系列、midjourney系列、minimax系列、
mureka系列、o系列、sora系列、veo系列
```

不存在 `google系列`、`TTS系列`、`whisper系列`，也不存在把 Kling/Mureka 误归入 GPT 的记录。

### 4.2 字段和格式

- 每个价格页表头精确等于 31 个 `PRICE_COLUMNS`。
- 前 26 列与 POC 样本顺序一致，后 5 列为合法扩展价格字段。
- 每个价格页字段说明精确等于 `FIELD_DESCRIPTIONS`。
- 第 1 行标题、第 2 行字段、第 3 行说明、第 4 行数据。
- 所有价格页冻结 `A4`，筛选覆盖到最后一列和最后一行。
- 所有工作表合并区域数为 0。
- 字段说明行高度不低于 285，长字段和 URL 自动换行。
- 已用 macOS Quick Look 对 26 个页签逐页预览，未发现重叠或关键文字截断。

### 4.3 POC 语义

- 覆盖模型数、厂商数、渠道数只统计 `is_history=0`。
- 覆盖渠道数按 `channel_name` 去重，因此多个品牌的 `aws` 只计一个，结果为 15。
- `样本示例` 输出 Gemini 系列全部 143 条计费记录。
- `种子抽样` 统计值留空，由采购方抽样后填写。
- `运维修复时长` 留空，待有真实故障和恢复时间后计算。
- 核心字段渠道备注已由原样例错误的 `AISTDIO` 修正为 `aws/vertexai/google`。

## 5. 官方价格源

| 品牌 | 渠道 | 官方主定价页 |
| --- | --- | --- |
| OpenAI | `openai` | `https://platform.openai.com/docs/pricing` |
| OpenAI | `azure` | `https://azure.microsoft.com/en-us/pricing/details/azure-openai/` |
| OpenAI | `aws` | `https://aws.amazon.com/bedrock/pricing/` |
| Anthropic | `anthropic` | `https://docs.anthropic.com/en/docs/about-claude/pricing` |
| Anthropic | `aws` | `https://aws.amazon.com/bedrock/pricing/` |
| Anthropic | `vertexai` | `https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn#claude-models` |
| Google | `google` | `https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn` |
| Google | `vertexai` | `https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn` |
| MiniMax | `minimax` | `https://platform.minimaxi.com/docs/guides/pricing-paygo` |
| GLM | `glm` | `https://open.bigmodel.cn/pricing` |
| Kimi | `kimi` | `https://platform.kimi.com/docs/pricing/chat` |
| DeepSeek | `deepseek` | `https://api-docs.deepseek.com/zh-cn/quick_start/pricing` |
| DeepSeek | `aws` | `https://aws.amazon.com/bedrock/pricing/` |
| volcengine | `volcengine` | `https://www.volcengine.com/pricing?tab=1&product=ark_bd`（配置保留官网完整查询串） |
| Kling | `kling` | `https://kling.ai/dev/pricing` |
| Mureka | `mureka` | `https://platform.mureka.ai/pricing` |
| Black Forest Labs | `bfl` | `https://bfl.ai/pricing` |
| Midjourney | `midjourney` | `https://docs.midjourney.com/hc/en-us/articles/27870484040333-Comparing-Midjourney-Plans` |
| Meta | `aws` | `https://aws.amazon.com/bedrock/pricing/` |

补充页：MiniMax Token Plan、Kimi 各模型和 Batch 定价页、Midjourney 官方 Help Center JSON
及其官方 Zendesk API 备用域名均在 `price_urls` 中配置。最终 1142 行的 `website_url` 全部属于
对应品牌/渠道配置的 URL 集合，没有跨渠道复用价格页。

## 6. 重点数据回归

- GLM-5.2：CNY，输入 `8`、输出 `28`、缓存命中 `2`，条件
  `输入tokens<=1000000`。
- Sora：包含 `sora-2 720p` 以及 `sora-2-pro 720p/1024p/1080p`，standard 和 batch
  分行。
- Anthropic Fast Mode：模型名追加 `-fast`；Anthropic 仅有官网、AWS、Vertex AI。
- DeepSeek 官网：中文价格页，CNY；AWS Bedrock 记录为 USD。
- MiniMax：按量 token、图片、语音、音乐、调用计费和 Token Plan 分别建模。
- Kling：积分按官网人民币等价输出 CNY，通用能力名称加 `Kling 功能模型-` 前缀。
- volcengine：品牌和渠道均为 `volcengine`，不使用 BytePlus。
- Mureka、FLUX、Midjourney、Llama 均在各自公认模型家族页。

## 7. Word/POC 原文冲突的最终处理

后续确认优先于原文示例：

| 原文或样例 | 最终处理 |
| --- | --- |
| 渠道示例含 `aistudio/AISTDIO` | 删除，Google 直连为 `google`，云渠道为 `vertexai` |
| 音频统一按小时 | 保持官网单位，分钟和小时分别枚举 |
| Gemini priority 1.8x、batch 0.5x | 不作为通用规则，只采集官网明确价格 |
| 国外 USD、国内 CNY | 改为官网来源币种；已确认的国内官网渠道均为 CNY |
| MiniMax 以积分举例 | 官网按量价格按实际计费采集；积分只用于 Token Plan 等真实积分项 |
| 按计费方式拆工作表 | 取消；一个模型家族一个 31 列宽表工作表 |
| 品牌/渠道合并单元格 | 取消；每行完整填写，便于筛选 |
| 仅原始 26 列 | 前 26 列保持兼容，新增 5 个价格承载字段，避免把新计费方式塞错列 |

## 8. 仍需真实运营数据的字段

以下不是代码缺陷，程序也不会伪造：

- 多数官网不公开价格首次生效日期。首次快照使用首次发现日；后续传入上一份 Excel 后，
  未调价记录沿用该日期。AWS 等明确给出生效日的来源使用官方日期。
- `运维修复时长` 只有在生产运行产生故障开始/恢复时间后才能统计。
- `种子抽样` 准确率由采购方根据 `样本示例` 对照官网后填写。

## 9. 验证门禁

本次新鲜验证结果：

```text
pytest: 146 passed
ruff: All checks passed
bash -n: passed
真实全量采集: 19/19 渠道成功，1142 records
记录/来源/家族/Excel 结构审计: passed
最终 POC 与核心字段页可视检查: passed
```
