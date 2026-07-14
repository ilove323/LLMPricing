# 大模型官方价格采集器设计文档

> 状态：当前实现设计，2026-07-14 校验。
>
> 需求依据：`大模型官方价格采集需求.docx`、`大模型官方价格数据POC.xlsx`，以及用户在
> 实施阶段确认的覆盖规则。配置中的实际 URL 是价格源唯一准确信息。

## 1. 目标与边界

系统从各品牌、各渠道的官方定价来源采集价格，统一为 `PriceRecord`，校验后直接生成一个
Excel 文件。

明确边界：

- 不使用数据库。
- 不提供查询 API、管理后台或网页界面。
- 运行时不启动 Chrome，不依赖 Playwright、Selenium 或图形桌面。
- 不做汇率换算，不臆造价格、倍率或生效日期。
- 一个品牌的一个渠道使用独立 collector；公共模块只提供 HTTP、解析、校验、历史合并和
  Excel 导出能力。
- 品牌、渠道、主定价页和补充定价页全部维护在 YAML 配置中。

## 2. 总体架构

```mermaid
flowchart LR
  A[pricing_sources.yaml] --> B[Typer CLI]
  B --> C[配置校验和渠道筛选]
  C --> D[线程池并发调度]
  D --> E[品牌+渠道 Collector]
  E --> F[PriceRecord 列表]
  F --> G[历史合并]
  G --> H[数据质量校验]
  H --> I[模型家族分类]
  I --> J[单个 Excel 宽表导出]
```

主要模块：

| 模块 | 职责 |
| --- | --- |
| `config.py` | 读取 YAML，校验品牌/渠道、URL、币种和 collector 命名 |
| `cli.py` | 参数解析、并发调度、失败汇总、历史输入、导出入口 |
| `http.py` | 统一 HTTP 客户端、重试和分页辅助能力 |
| `collectors/` | 各品牌/渠道官方页面或 API 的独立解析实现 |
| `models.py` | 31 列宽表、枚举、价格字段和身份字段定义 |
| `validate.py` | 必填、枚举、格式、价格字段和唯一性校验 |
| `export/excel.py` | 历史合并、家族分类、POC 指标和 Excel 样式 |
| `scripts/collect_prices.sh` | Linux 防重入、临时文件和原子替换 |

## 3. 配置设计

配置文件是 `configs/pricing_sources.yaml`：

```yaml
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        price_urls: []
        collector: openai_openai
        currency: USD
        enabled: true
```

约束：

- `channel_name` 必须匹配 `[a-z][a-z0-9_]*`。
- 一个 `vendor_name/channel_name` 只能出现一次。
- `collector` 必须以规范化后的品牌名开头，例如 `Black Forest Labs` 对应
  `black_forest_labs_`。
- `website_url` 和 `price_urls` 必须是有效的 HTTP(S) 官方定价地址。
- 币种只允许 `USD`、`CNY`，渠道级 `currency` 可以覆盖品牌默认值。
- `price_urls` 用于同一渠道存在多个价格页的情况，不允许把其他渠道页面作为补充页。

当前有 19 个启用的品牌/渠道组合，每个组合在 registry 中都有专属 collector：

| 品牌 | 渠道 | Collector |
| --- | --- | --- |
| OpenAI | `openai` | `openai_openai` |
| OpenAI | `azure` | `openai_azurefoundry` |
| OpenAI | `aws` | `openai_awsbedrock` |
| Anthropic | `anthropic` | `anthropic_anthropic` |
| Anthropic | `aws` | `anthropic_awsbedrock` |
| Anthropic | `vertexai` | `anthropic_vertexai` |
| Google | `google` | `google_google` |
| Google | `vertexai` | `google_vertexai` |
| MiniMax | `minimax` | `minimax_minimax` |
| GLM | `glm` | `glm_glm` |
| Kimi | `kimi` | `kimi_kimi` |
| DeepSeek | `deepseek` | `deepseek_deepseek` |
| DeepSeek | `aws` | `deepseek_awsbedrock` |
| volcengine | `volcengine` | `volcengine_volcengine` |
| Kling | `kling` | `kling_kling` |
| Mureka | `mureka` | `mureka_mureka` |
| Black Forest Labs | `bfl` | `black_forest_labs_bfl` |
| Midjourney | `midjourney` | `midjourney_midjourney` |
| Meta | `aws` | `meta_awsbedrock` |

Anthropic 不配置 Azure 渠道；Google 直连 Gemini API 使用 `google`，Google Cloud 使用
`vertexai`。项目中不存在 `aistudio`、`AISTDIO`、`BytePlus` 渠道。

## 4. Collector 设计

每个 collector 实现相同接口：

```python
class Collector:
    name: str

    def collect(
        self,
        source: ChannelSource,
        context: RunContext,
    ) -> list[PriceRecord]:
        ...
```

职责边界：

- collector 只解析自己品牌和渠道的官方来源。
- HTML、官方 JSON、匿名价格 API、前端引用的官方数据 chunk 均可作为来源。
- 解析结果必须保留来源单位和来源币种。
- 同一模型的不同阶梯、区域、部署类型和流量类型分别输出一行。
- `bill_condition` 输出人类可读条件，不暴露网页内部 key。
- API 有分页时必须沿 `next`、游标或官方结束标记循环，并设置最大页数保护。
- collector 返回空列表视为失败，不能生成看似完整的空渠道结果。

多个品牌的 AWS collector 可以复用 AWS Bedrock 解析基类，但配置入口、registry 实例和模型
过滤规则仍按品牌隔离。这满足“每个品牌的每个渠道单独 collector”，同时避免复制公共分页和
价格 JSON 解析代码。

## 5. 数据模型

所有明细页固定使用 31 列：

```text
vendor_name
channel_name
model_name
model_type
bill_type
bill_condition
traffic_type
input_token_price
output_token_price
thought_token_price
cache_read_price
cache_creation_price
cache_creation_5m_price
cache_creation_1h_price
input_audio_price
video_count_price
video_duration_price
image_gen_price
char_input_price
audio_duration_price
credits_unit_price
currency
website_url
effective_date
update_time
is_history
music_count_price
subscription_month_price
call_count_price
image_megapixel_price
music_duration_price
```

前 26 列与 POC `样本示例` 顺序一致；后 5 列用于 Word 允许自定义但原样例没有价格承载列的
音乐、订阅、调用、百万像素和 30 秒音乐计费。

### 5.1 模型类型

支持：`生文`、`生图`、`视频`、`音频`、`多模态`、`编码推理`、`音乐`、`积分`、
`微调`、`向量`。Word 已列出的类型优先使用，新增类型只在模型能力确实超出原枚举时使用。

### 5.2 计费方式与价格字段

`bill_type` 与可填写价格字段是一一约束关系：

| bill_type | 允许价格字段 |
| --- | --- |
| `按输入输出tokens(百万)` | token、缓存、音频输入 token 字段 |
| `按视频生成时长(秒)` | `video_duration_price` |
| `按视频生成条数(条)` | `video_count_price` |
| `按图片生成数量(张)` | `image_gen_price` |
| `按图片像素数量(百万像素)` | `image_megapixel_price` |
| `按输入字符长度(万)` | `char_input_price` |
| `按音频生成时长(分钟/时)` | `audio_duration_price` |
| `按音乐生成数量(首)` | `music_count_price` |
| `按音乐生成时长(30秒)` | `music_duration_price` |
| 歌词、音色、训练、音频处理、调用次数 | `call_count_price` |
| `按订阅价格(月)` | `subscription_month_price` |
| `按生成消耗积分(个)` | `credits_unit_price` |

每行必须至少有一个适用价格字段；其他价格字段必须为空。官网明确免费时允许数值 `0`，
不适用时必须为 `None`，导出为 Excel 空单元格。

### 5.3 流量、币种和单位

- `traffic_type` 支持 `standard`、`priority`、`batch`、`flex`。
- `flex` 表示官网明确提供的灵活/弹性档位，不是公式换算。
- 不把 Word 示例中的 `priority=1.8x`、`batch=0.5x` 当通用规则；只采集官网明确价格。
- 官网 USD 就写 USD，官网 CNY 就写 CNY，不按品牌国别强制覆盖。
- 音频分钟/小时、音乐 30 秒、图片百万像素均保持官网单位，不做隐式换算。

## 6. 历史版本设计

CLI 可选读取上一份由本项目导出的 Excel：

1. 无上一份：所有当前记录写 `is_history=0`。
2. 同一身份同价：当前行继续为 `0`，沿用旧 `effective_date`。
3. 同一身份调价：旧行改为 `1`，新行写 `0`。
4. 上一份存在、本次消失：旧行写 `1`。
5. 既有历史行去重后继续保留。

身份字段为 `vendor_name`、`channel_name`、`model_name`、`model_type`、`bill_type`、
`bill_condition`、`traffic_type`、`currency`。全部价格值构成价格签名。

官网明确提供生效日期时优先使用；官网未提供时，首次发现日作为生效日期。持续传入上一份
Excel 后，未调价记录会沿用首次发现日，不会每次重置。

## 7. 模型家族与 Excel

Excel 始终是一个文件，不按计费方式拆文件或拆页。工作表包括：

- `数据POC方案`
- `核心字段`
- `样本示例`，仅包含 Gemini 系列全部渠道记录
- `全量数据`
- 每个业界通用模型家族一个工作表

家族识别优先级：模型产品名高于厂商兜底。典型结果包括 `GPT系列`、`o系列`、
`sora系列`、`gpt-image系列`、`claude系列`、`gemini系列`、`veo系列`、`imagen系列`、
`glm系列`、`deepseek系列`、`kimi系列`、`minimax系列`、`kling系列`、`mureka系列`、
`flux系列`、`llama系列`。

规则示例：

- Mureka/Kling 按自己的产品家族分类，不因通用名称进入 GPT。
- Google 的 Veo、Imagen、Gemma、Lyria 不进入 Gemini。
- OpenAI 的 Sora、gpt-image、o 系列不进入 GPT；带 `gpt-` 前缀的 realtime/whisper 仍为 GPT。
- Anthropic Fast Mode 在模型名后追加 `-fast`，避免同名不同价。

所有价格页使用相同 31 列宽表，不适用列留空。第 1 行标题、第 2 行字段、第 3 行说明、
第 4 行数据；不合并单元格，每行重复写品牌和渠道。长内容换行，列宽按内容上限调整，
冻结 `A4`，筛选覆盖完整表格。

## 8. 并发和失败语义

CLI 默认 `workers=10`，用 `ThreadPoolExecutor` 按渠道并发。`workers=1` 时走串行路径。

渠道调度并发与实际 HTTP 并发分开控制：HTTP 层使用进程内信号量将同时请求数限制为 `6`，
避免终端网络代理或目标站点在集中 TLS 握手时返回 `UNEXPECTED_EOF_WHILE_READING`。连接类
网络错误和可重试状态码最多尝试 `5` 次，普通请求超时最多尝试 `2` 次，采用带随机抖动的
指数退避；collector 首次返回空记录时，调度层等待后再完整采集一次，以处理成功状态码下的
临时空壳页面。Midjourney 官方 API 单次请求限制为 `10` 秒，并配置官方 Zendesk API 备用域名。

默认：

- 收集所有失败后退出非零。
- 有任何失败就不导出 Excel。
- `--fail-fast` 可在首个失败时终止调度。
- `--allow-partial` 仅用于排障，允许导出成功渠道，但进程仍退出非零。

这种语义防止部分结果覆盖稳定文件。生产脚本另用临时文件和原子 `mv`，即使采集失败也保留
上一份完整 Excel。

## 9. 自动化运行

`scripts/collect_prices.sh`：

- 检查 `.venv/bin/llm-pricing` 和 `flock`。
- 校验并发参数为正整数。
- 通过锁文件防止定时任务重叠。
- 如稳定 Excel 存在则传入 `--previous-excel`。
- 临时文件采集成功后原子替换稳定文件。

systemd timer 每天执行四次并启用 `Persistent=true`，满足 T+1 全量更新，并将新模型/调价的
自动发现窗口缩短到最多一个调度周期。实际生产可根据官网限流和同步 SLA 调整频率。

## 10. 质量门禁和测试

配置门禁：结构、渠道小写、URL、币种、重复品牌/渠道、collector 品牌前缀。

记录门禁：必填字段、日期格式、URL、枚举、非负有限价格、计费方式与价格字段匹配、活跃
价格身份唯一、历史版本去重。

测试分层：

- collector fixture 测试覆盖各页面结构和关键模型。
- 公共测试覆盖配置、并发、HTTP、历史、家族分类、Excel 格式和部署资产。
- 真实全量采集用于发布前集成验证，不作为离线单元测试依赖。
- 最终 Excel 进行结构扫描和逐工作表可视检查。

验收命令：

```bash
.venv/bin/pytest -q
.venv/bin/ruff check src tests
bash -n scripts/collect_prices.sh
.venv/bin/llm-pricing collect \
  --config configs/pricing_sources.yaml \
  --output output/llm_pricing.xlsx \
  --workers 10
```

## 11. 架构决策

### ADR-001：不落库

状态：已实施。每次采集在内存中规范化，直接导出 Excel；跨次历史由上一份 Excel 提供。

### ADR-002：配置保存品牌、渠道和全部价格页

状态：已实施。URL 变更不需要修改公共流程；collector 仍负责适配页面结构。

### ADR-003：品牌+渠道级 Collector

状态：已实施。正式入口不使用品牌级通用 collector；共享代码只作为基类或解析工具。

### ADR-004：单 Excel、模型家族宽表

状态：已实施。所有计费方式保留在同一模型家族页，通过 `bill_type` 和相应价格字段区分。

### ADR-005：终端 HTTP 采集

状态：已实施。生产依赖中没有浏览器库，源代码和脚本没有 Chrome/Playwright 调用。
