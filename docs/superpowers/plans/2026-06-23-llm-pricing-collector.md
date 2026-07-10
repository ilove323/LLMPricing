# 大模型官方价格采集器实施计划与验收记录

> 状态：已按当前需求实施，2026-07-10 更新。
>
> 本文只记录当前范围、实施结果和验收门禁；已经撤销的早期方案不再保留。

## 1. 交付目标

在 Linux 终端中运行一个配置驱动的 Python CLI，并发采集官方价格后直接生成单个 Excel：

- 不落库。
- 不启动浏览器。
- 品牌、渠道和官方价格页配置化。
- 每个品牌/渠道使用独立 collector。
- 同一模型的不同渠道、流量类型、阶梯和部署条件各占一行。
- Excel 按业界通用模型家族拆工作表，每个工作表使用统一 31 列宽表。
- 可选上一份 Excel 判断调价并保留历史。
- 生产脚本定时运行时防重入、失败不覆盖稳定文件。

## 2. 实施阶段

### 阶段 A：需求和数据契约

实施项：

- 从 Word 提取 26 个原始字段、模型类型、计费方式、更新规则和渠道规则。
- 从 POC Excel 提取 18 个核心字段、统计指标和 Gemini 样本表结构。
- 应用后续确认：音频保持官网分钟/小时、渠道为 `google`/`vertexai`、不使用
  `aistudio`、不把通用倍率当价格、所有家族页输出宽表、不合并单元格。
- 为音乐、订阅、调用、百万像素、30 秒音乐增加 5 个承载价格的扩展字段。

验收标准：

- `PRICE_COLUMNS` 前 26 列与 POC 顺序一致，总计 31 列。
- 每个 `bill_type` 只允许相应价格字段有值。
- 所有必填字段、枚举和日期格式都有程序校验。

### 阶段 B：配置和 Collector 架构

实施项：

- 建立 `configs/pricing_sources.yaml`。
- 为 19 个品牌/渠道组合注册 19 个独立 collector。
- 同一渠道多个价格页通过 `price_urls` 配置。
- 配置加载时校验 URL、币种、渠道小写、重复键和 collector 品牌前缀。
- API 采集器实现完整分页或官方组件/价格 JSON 遍历。

验收标准：

- 配置中的每个启用 collector 都能在 registry 找到。
- registry 没有未配置的浏览器 collector。
- 运行时源代码、依赖和脚本无 Chrome/Playwright/Selenium 引用。
- 任一 collector 返回空结果即判失败。

### 阶段 C：官方渠道覆盖

实施范围：

| 品牌 | 渠道 |
| --- | --- |
| OpenAI | 官网、Azure OpenAI、AWS Bedrock |
| Anthropic | 官网、AWS Bedrock、Vertex AI |
| Google | Gemini API、Vertex AI |
| MiniMax | 官网按量和 Token Plan |
| GLM | 智谱开放平台 |
| Kimi | Kimi API Platform 多个定价页 |
| DeepSeek | 中文官网、AWS Bedrock |
| volcengine | 火山引擎 Ark |
| Kling | Kling API |
| Mureka | Mureka Platform |
| Black Forest Labs | BFL/FLUX |
| Midjourney | 官方套餐页和官方 Help Center API |
| Meta | AWS Bedrock/Llama |

专项验收：

- OpenAI 视频包含 Sora 2 与 Sora 2 Pro 的 720p、1024p、1080p。
- Anthropic Fast Mode 模型名追加 `-fast`；无 Anthropic/Azure 渠道。
- GLM 包含 GLM-5.2，人民币价格为输入 8、输出 28、缓存命中 2。
- DeepSeek、GLM、Kimi、MiniMax、volcengine、Kling 官网渠道为 CNY。
- MiniMax 按量价格实际解析，Token Plan 单独表达订阅和积分，不冒充按量 token 价。
- volcengine 不使用 BytePlus。
- Mureka、Kling、FLUX、Midjourney 按品牌/渠道和真实计费语义分类。

### 阶段 D：模型家族和 Excel

实施项：

- 名称优先、厂商兜底的模型家族分类器。
- `数据POC方案`、`核心字段`、`样本示例`、`全量数据` 四个固定工作表。
- 每个模型家族一个额外工作表。
- 所有明细页固定 31 列，不因计费方式裁剪列。
- 标题、字段名、字段说明、数据分别位于第 1 至第 4 行。
- 每行完整填写品牌和渠道，不合并单元格。
- 自动换行、内容适配列宽、固定说明行高度、冻结窗格和筛选。

家族验收：

- Claude、Gemini、GPT、o、Sora、Veo、Imagen、GLM、DeepSeek、Kimi、MiniMax、
  Kling、Mureka、FLUX、Llama 等分别成页。
- 不出现笼统的 `google系列`。
- Kling/Mureka 不进入 GPT。
- Veo/Imagen 不进入 Gemini。
- `gpt-realtime-whisper` 进入 GPT，Mureka `TTS Model` 进入 Mureka。

### 阶段 E：历史和一致性

实施项：

- `--previous-excel` 读取上一份 `全量数据`。
- 无上一份时全部当前价。
- 未调价行沿用旧生效日期。
- 调价行保留旧版本并写入新版本。
- 消失的价格身份转为历史。
- 导出前检查活跃身份唯一性和历史版本重复。

验收标准：

- 同一身份同价不会产生重复当前行。
- 同一身份不同价产生一条历史和一条当前记录。
- 所有已存在历史版本在下一轮继续保留。

### 阶段 F：并发、失败和 Linux 自动化

实施项：

- CLI 默认 10 个 worker 并发渠道采集。
- 支持串行、品牌过滤、渠道过滤、快速失败和排障性部分导出。
- 默认任一渠道失败不导出。
- Shell 生产入口用 `flock` 防重入、`mktemp` 写临时文件、`mv` 原子替换。
- systemd timer 每天四次执行并启用停机补跑。

验收标准：

- `workers<1` 明确报错。
- 并发和串行路径均有单元测试。
- Shell 语法检查通过。
- 定时服务使用稳定 Excel 作为下一轮历史输入。

## 3. 验收矩阵

| 门禁 | 命令或证据 | 通过条件 |
| --- | --- | --- |
| 单元/回归测试 | `.venv/bin/pytest -q` | 0 failed |
| 静态检查 | `.venv/bin/ruff check src tests` | 0 errors |
| Shell 语法 | `bash -n scripts/collect_prices.sh` | 退出码 0 |
| 配置/registry | 配置审计脚本 | 19/19 对应，0 缺失 |
| 真实采集 | `llm-pricing collect --workers 10` | 19 个渠道全成功 |
| 数据校验 | `validate_records` 和最终工作簿审计 | 0 重复、0 错币种、0 错字段 |
| Excel 结构 | `openpyxl` 结构扫描 | 31 列、无合并、完整筛选/冻结 |
| Excel 视觉 | 每个工作表预览 | 无重叠、无关键文字截断 |
| 终端运行 | 源码/依赖搜索 | 0 浏览器运行依赖 |

## 4. 完成定义

只有同时满足以下条件才算交付完成：

1. Word、POC 和后续确认项都有可执行实现或明确、非伪造的人工字段处理。
2. 配置中的全部启用渠道真实采集成功，不能用静态硬编码价格掩盖失败。
3. 最终 Excel 通过记录级、结构级和可视检查。
4. 测试、lint、Shell 校验全部通过。
5. README、当前设计和符合性审计与代码行为一致。

当前实测结果记录在 `docs/requirements_compliance_audit.md`，统计公式记录在
`docs/statistics_methodology.md`。
