# LLMPricing

配置驱动的大模型官方价格采集 CLI。程序不落库、不启动浏览器，直接通过 HTTP 请求官方
定价页、官方 JSON/API 或页面引用的官方数据文件，规范化后导出一个 Excel 快照。

需求依据为 `大模型官方价格采集需求.docx` 和 `大模型官方价格数据POC.xlsx`。当前实现采用
“一个品牌的一个渠道对应一个 collector”，品牌、渠道和全部价格页维护在
`configs/pricing_sources.yaml`。

## 环境安装

要求 Python 3.11 及以上。项目统一使用 `venv`：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[dev]"
```

运行时不需要 Chrome、Playwright、Selenium 或图形桌面，适合 Linux 终端和 systemd。
生产环境需要 `flock`；建议安装 `curl`，用于 Midjourney 官方 Help Center 在 HTTP 客户端被
限流时的终端级备用请求。

## 执行采集

全量采集并导出：

```bash
.venv/bin/llm-pricing collect \
  --config configs/pricing_sources.yaml \
  --output output/llm_pricing.xlsx
```

默认以 `10` 个线程并发执行渠道 collector。`--workers 1` 可用于串行排障；
`--only-vendor` 和 `--only-channel` 可缩小采集范围。

为避免大量官网同时建立 TLS 连接导致偶发 EOF，HTTP 层最多同时发出 `6` 个请求；连接类
网络错误最多尝试 `5` 次，普通请求超时最多尝试 `2` 次，均使用带随机抖动的指数退避。
collector 首次返回空页面时会自动再采集一次。这些保护不会改变 `--workers 10` 的渠道调度
并发度。

默认采用全有或全无策略：任一渠道请求失败、返回空结果或数据校验失败时，不生成新的 Excel。
仅排障时可显式使用 `--allow-partial` 输出成功渠道的数据；该命令仍以非零状态退出。

完整参数：

```bash
.venv/bin/llm-pricing collect --help
```

## 历史价格

上一份 Excel 是唯一历史输入，不使用数据库：

```bash
.venv/bin/llm-pricing collect \
  --config configs/pricing_sources.yaml \
  --previous-excel output/old_llm_pricing.xlsx \
  --output output/new_llm_pricing.xlsx
```

- 不传 `--previous-excel`：全部记录 `is_history=0`。
- 价格身份和价格均未变化：保留当前行并沿用上一份 `effective_date`。
- 同一价格身份发生调价：旧行写为 `is_history=1`，新行写为 `0`。
- 上一份存在、本次已消失：旧行保留并写为 `is_history=1`。

价格身份由厂商、渠道、模型、模型类型、计费方式、计费条件、流量类型和币种共同确定。

## Linux 自动执行

`scripts/collect_prices.sh` 提供生产入口：使用 `flock` 防重入，先写临时文件，成功后原子替换
`output/llm_pricing.xlsx`；稳定文件存在时自动作为上一份 Excel 参与历史合并。

```bash
scripts/collect_prices.sh
```

支持以下环境变量：

- `LLM_PRICING_PROJECT_DIR`
- `LLM_PRICING_CONFIG`
- `LLM_PRICING_OUTPUT_DIR`
- `LLM_PRICING_CURRENT_EXCEL`
- `LLM_PRICING_CLI`
- `LLM_PRICING_WORKERS`，默认 `10`
- `LLM_PRICING_LOCK_FILE`

`deploy/systemd/llm-pricing.service` 和 `deploy/systemd/llm-pricing.timer` 是 Linux 示例单元，
默认项目目录为 `/opt/llm-pricing`，每天 `00:15`、`06:15`、`12:15`、`18:15` 自动全量采集，
机器停机后由 `Persistent=true` 补跑。部署到其他目录时先修改 service 中的路径。

```bash
sudo cp deploy/systemd/llm-pricing.service deploy/systemd/llm-pricing.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now llm-pricing.timer
systemctl list-timers llm-pricing.timer
```

## 价格源配置

每个启用渠道必须配置：

- `vendor_name`：导出的品牌名称。
- `default_currency`：品牌默认币种，只允许 `USD` 或 `CNY`。
- `channel_name`：导出渠道名，必须为小写英文。
- `website_url`：该渠道的主官方定价页。
- `price_urls`：可选，同一渠道的其他官方价格页。
- `collector`：该品牌和渠道专属的 collector 名称。
- `currency`：渠道币种，可覆盖品牌默认币种。
- `enabled`：是否启用。

当前配置共 19 个品牌/渠道组合：

| 品牌 | 渠道 |
| --- | --- |
| OpenAI | `openai`、`azure`、`aws` |
| Anthropic | `anthropic`、`aws`、`vertexai` |
| Google | `google`、`vertexai` |
| MiniMax | `minimax` |
| GLM | `glm` |
| Kimi | `kimi` |
| DeepSeek | `deepseek`、`aws` |
| volcengine | `volcengine` |
| Kling | `kling` |
| Mureka | `mureka` |
| Black Forest Labs | `bfl` |
| Midjourney | `midjourney` |
| Meta | `aws` |

完整 URL 以 `configs/pricing_sources.yaml` 为准。配置加载时会校验 URL、币种、渠道命名、
品牌/渠道唯一性，以及 collector 名称必须以规范化品牌名开头。

## Excel 输出契约

一个 Excel 包含以下工作表：

- `数据POC方案`：按 POC 定义计算覆盖模型数、厂商数、渠道数、最近一个月新增模型数和
  核心字段非空率；运维修复时长、种子抽样结果不伪造，留给真实运维/采购抽样填写。
- `核心字段`：原 POC 的 18 个核心字段。
- `样本示例`：Gemini 系列所有渠道的当前及历史计费记录，供采购方抽样。
- `全量数据`：全部记录的统一宽表。
- 模型家族页：`GPT系列`、`claude系列`、`gemini系列`、`glm系列`、`deepseek系列`、
  `kimi系列`、`minimax系列`、`sora系列`、`veo系列`、`kling系列` 等。

每个价格明细页均为相同的 31 列宽表：前 26 列严格保持 POC `样本示例` 的字段顺序，
后 5 列为 `music_count_price`、`subscription_month_price`、`call_count_price`、
`image_megapixel_price`、`music_duration_price`。不适用字段留空，不写 `0`；官方明确免费时
可以写 `0`。

明细页第 1 行是标题，第 2 行是字段名，第 3 行是字段描述，第 4 行开始是数据。所有行完整
写入品牌和渠道，不合并单元格；字段说明和长内容自动换行，列宽按内容设置，冻结到 `A4`，
并对完整数据范围开启筛选。

模型家族按业界通用产品名称优先分类，再按厂商兜底：Claude、Gemini、GPT、o、Sora、
Veo、Imagen、GLM、DeepSeek、Kimi、MiniMax、Kling、Mureka、FLUX、Llama 等不会互相混入。
例如 Mureka/Kling 不会进入 GPT 系列，Veo/Imagen 不会进入 Gemini 系列，
`gpt-realtime-whisper` 仍归 GPT 系列。

## 数据语义

- 币种保持官网原币种，不做汇率换算；国内品牌的官网直连渠道使用已核实的人民币定价页，
  同一品牌的 AWS 等海外渠道保留 USD。
- 音频、音乐、图片像素等价格保持官网计价单位，不擅自换算；分钟就是分钟，小时就是小时。
- `bill_condition` 使用可读条件，例如 `输入tokens>=32000`、`部署类型: Global`、
  `视频生成; 720p`，不暴露内部枚举键。
- `traffic_type` 只记录官网明确提供的 `standard`、`priority`、`batch`、`flex` 价格，
  不使用通用 `1.8x` 或 `0.5x` 推导。
- Anthropic 官网的 Fast Mode 记录在模型名后追加 `-fast`，避免同名不同价。
- `website_url` 始终写该行实际使用的官方渠道价格页，不用其他渠道页面代替。

## 质量门禁

导出前会检查必填字段、日期格式、URL、枚举、非负有限价格、`bill_type` 与价格字段对应关系、
活跃价格身份唯一性。collector 返回零行也视为渠道失败。分页 API 必须循环到官方结束标记，
不能假设第一页包含全部结果。

测试与静态检查：

```bash
.venv/bin/pytest -q
.venv/bin/ruff check src tests
bash -n scripts/collect_prices.sh
```

需求符合性和当前真实采集结果见 `docs/requirements_compliance_audit.md`，POC 指标公式见
`docs/statistics_methodology.md`。
