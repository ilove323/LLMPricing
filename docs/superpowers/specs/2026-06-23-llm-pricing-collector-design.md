# 大模型官方价格采集器设计文档

## 目标

本项目建设一个配置驱动的大模型官方价格采集工具。工具在每次运行时读取品牌、渠道和价格网页配置，实时采集官方价格，规范化为统一字段，并直接生成 Excel 文件。

第一版明确不建设数据库、不提供查询 API、不提供管理后台。每次运行的 Excel 是一次完整价格快照，适合人工查看、归档、上传或交给下游系统处理。

## 需求摘要

### 功能需求

- 覆盖国外和国内主流大模型品牌，包括 GPT、Claude、Gemini、Veo、Doubao、Kling、GLM、Kimi、MiniMax 等系列。
- 同一模型在不同渠道价格不同时分行记录，例如 Anthropic 直连、AWS Bedrock、Vertex AI、Azure 等。
- 同一模型在不同流量类型价格不同时分行记录，流量类型包括 `standard`、`priority`、`batch`。
- 同一模型存在阶梯计费时，不同阶梯分行记录，`bill_condition` 写明条件；无阶梯时填 `default`。
- 品牌、渠道、价格网页地址维护在专门配置文件中，代码中不硬编码官网价格 URL。
- 输出 Excel 使用 Word 需求中的字段集合和字段顺序。
- 输出 Excel 中 `vendor_name` 和 `channel_name` 需要按连续相同值纵向合并单元格。
- 查询分页 API 时，从第一版开始实现分页采集，不能假设单页包含全部结果。

### 非功能需求

- 可维护性：新增品牌或渠道时，优先改配置和新增“品牌 + 渠道”级 collector，不修改公共流程。
- 可追溯性：每行数据保留 `website_url`、`effective_date`、`update_time`。
- 可验证性：输出前进行字段必填、枚举、价格字段和合并范围校验。
- 可扩展性：支持 HTML 静态页、文档页、JSON API、分页 API 和必要时的浏览器渲染采集。
- 运行方式：本地 CLI 执行，适合手动运行或被定时任务调用。

## 推荐方案

采用 Python CLI + YAML 配置 + “品牌 + 渠道”级插件式采集器 + Excel 导出器。

该方案把变化快的价格网页 URL 放在 `configs/pricing_sources.yaml`，把每个品牌的每个渠道解析逻辑放在独立 collector 中，把字段校验、排序、Excel 样式和合并单元格作为公共能力复用。即使同一个品牌有多个渠道，也不共用一个品牌级 collector；公共代码只沉淀为解析工具、分页工具和导出工具。

不采用数据库，因为用户已明确要求“当场查询完就落 Excel”。不采用管理后台，因为第一版核心目标是采集和交付 Excel 快照。

## 备选方案与取舍

### 方案一：单脚本采集

一个 Python 文件完成配置读取、网页请求、解析、清洗和 Excel 生成。

- 优点：实现最快，文件少。
- 缺点：品牌和渠道增多后逻辑会堆叠，测试困难，后续维护成本高。
- 结论：不推荐作为项目结构，只适合临时验证。

### 方案二：配置驱动的插件式采集器

配置文件维护品牌、渠道和价格网页；每个品牌的每个渠道使用独立 collector；公共模块负责校验和 Excel 导出。

- 优点：边界清楚，方便新增品牌，适合官网页面格式差异大的价格采集场景。
- 缺点：初始文件数量比单脚本多。
- 结论：推荐作为第一版架构。

### 方案三：全量 Playwright 浏览器采集

所有价格网页都通过浏览器打开后解析 DOM。

- 优点：适合强 JavaScript 渲染页面。
- 缺点：运行慢、部署依赖重、页面结构变化时更脆弱。
- 结论：不作为默认方案，只作为特定品牌 + 渠道 collector 内部的 fallback 实现方式。

## 系统架构

```mermaid
flowchart LR
  A["configs/pricing_sources.yaml"] --> B["CLI 命令"]
  B --> C["配置读取与校验"]
  C --> D["Collector Registry"]
  D --> E["品牌 + 渠道 Collector"]
  E --> F["标准价格行 PriceRecord"]
  F --> G["字段校验与排序"]
  G --> H["Excel 导出器"]
  H --> I["合并 vendor_name / channel_name 单元格"]
  I --> J["output/llm_pricing_YYYY-MM-DD_HHMMSS.xlsx"]
```

## 目录结构

```text
LLMPricing/
  configs/
    pricing_sources.yaml
  docs/
    superpowers/
      specs/
        2026-06-23-llm-pricing-collector-design.md
  src/
    llm_pricing/
      __init__.py
      cli.py
      config.py
      models.py
      validate.py
      collectors/
        __init__.py
        base.py
        openai_openai.py
        openai_azure.py
        anthropic_anthropic.py
        anthropic_aws.py
        google_vertexai.py
        google_google.py
        volcengine_doubao.py
      parsers/
        __init__.py
        money.py
        conditions.py
      export/
        __init__.py
        excel.py
  tests/
    test_config.py
    test_validate.py
    test_excel_export.py
    collectors/
      test_openai_openai.py
      test_anthropic_anthropic.py
```

## 配置文件设计

配置文件路径固定为 `configs/pricing_sources.yaml`，允许 CLI 通过参数覆盖。

示例：

```yaml
brands:
  - vendor_name: OpenAI
    default_currency: USD
    channels:
      - channel_name: openai
        website_url: https://platform.openai.com/docs/pricing
        collector: openai
        enabled: true

      - channel_name: azure
        website_url: https://azure.microsoft.com/pricing/details/cognitive-services/openai-service/
        collector: azure_openai
        enabled: true

  - vendor_name: Anthropic
    default_currency: USD
    channels:
      - channel_name: anthropic
        website_url: https://docs.anthropic.com/en/docs/about-claude/pricing
        collector: anthropic
        enabled: true

      - channel_name: aws
        website_url: https://aws.amazon.com/bedrock/pricing/
        collector: aws_bedrock
        enabled: true

  - vendor_name: Google
    default_currency: USD
    channels:
      - channel_name: vertexai
        website_url: https://cloud.google.com/vertex-ai/generative-ai/pricing
        collector: google_vertexai
        enabled: true

      - channel_name: google
        website_url: https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn
        collector: google_google
        enabled: true
```

配置规则：

- `vendor_name`：品牌名称，写入 Excel 的 `vendor_name`。
- `default_currency`：品牌默认货币，国外模型通常为 `USD`，国内模型通常为 `CNY`。
- `channel_name`：渠道名称，使用小写英文，例如 `openai`、`anthropic`、`aws`、`vertexai`、`google`、`azure`。
- `website_url`：官方价格页面或官方价格 API 地址。
- `collector`：采集器名称，由 Collector Registry 映射到具体实现。
- `enabled`：是否启用该渠道采集。

## 标准数据模型

每个品牌 + 渠道 collector 统一输出 `PriceRecord`，字段与需求文档保持一致。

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
```

字段规则：

- 必填字段不能为空：`vendor_name`、`channel_name`、`model_name`、`model_type`、`bill_type`、`bill_condition`、`traffic_type`、`currency`、`website_url`、`effective_date`、`update_time`、`is_history`。
- 不适用的价格字段留空，不填 `0`。
- 无阶梯计费时 `bill_condition` 填 `default`。
- 默认流量类型为 `standard`。
- 第一版不落库，因此默认 `is_history` 为 `0`。
- `effective_date` 优先从官网解析；无法解析时使用运行日期，并在日志中记录。
- `update_time` 使用当前运行时间，格式为 `yyyy-MM-dd HH:mm:ss`。

## 采集器设计

所有采集器实现同一个接口。collector 的粒度固定为“品牌 + 渠道”，例如 `openai_openai`、`openai_azure`、`anthropic_anthropic`、`anthropic_aws`、`google_vertexai`。不设置品牌级 collector，也不设置跨品牌通用 collector 作为正式采集入口。

```python
class Collector:
    name: str

    def collect(self, source: ChannelSource, run_context: RunContext) -> list[PriceRecord]:
        ...
```

公共流程负责：

- 读取配置。
- 过滤 `enabled: false` 的渠道。
- 根据 `collector` 找到采集器。
- 调用采集器返回标准价格行。
- 补齐公共字段，例如 `vendor_name`、`channel_name`、`website_url`、`currency`、`update_time`。
- 校验并排序。
- 导出 Excel。

采集器负责：

- 请求官方价格网页或官方 API。
- 解析模型、计费方式、价格、阶梯条件、流量类型和生效日期。
- 将不同渠道、不同阶梯、不同流量类型拆为多条 `PriceRecord`。
- 对分页 API 完整翻页采集。

共享逻辑允许放在公共工具模块中，例如 HTTP 请求、分页循环、HTML 表格抽取、金额解析、日期解析和条件解析。但这些共享模块不能替代品牌 + 渠道 collector；配置文件中的 `collector` 必须始终指向一个具体品牌 + 渠道 collector。

## 分页 API 规则

任何 API 型采集器必须从第一版开始实现分页循环。

通用约束：

- 不能只请求第一页后结束。
- 不能依赖“当前结果数量少于 page_size”作为唯一终止条件，除非该 API 明确这样定义。
- 优先使用官方返回的 `next_page_token`、`next`、`cursor`、`has_more` 或分页链接。
- 每次请求记录页码、游标和返回条数，方便排查漏采。
- 设置最大页数保护，避免接口异常导致无限循环。

伪代码：

```text
cursor = None
page_number = 1

while True:
  response = request_page(cursor=cursor, page_number=page_number)
  records += parse_response(response)

  next_cursor = extract_next_cursor(response)
  if no_next_page(response, next_cursor):
    break

  cursor = next_cursor
  page_number += 1
```

## Excel 导出设计

Excel 文件默认输出到 `output/llm_pricing_YYYY-MM-DD_HHMMSS.xlsx`。

### 工作表

第一版只生成一个工作表：`pricing`。

表头顺序严格按标准数据模型字段顺序输出。

### 排序规则

导出前按以下字段排序：

```text
vendor_name -> channel_name -> model_type -> model_name -> traffic_type -> bill_condition
```

排序是合并单元格的前置条件。未排序数据不能直接合并。

### 合并单元格规则

- `vendor_name`：连续相同品牌的行纵向合并。
- `channel_name`：在同一品牌范围内，连续相同渠道的行纵向合并。
- 表头不参与合并。
- 只有合并范围大于一行时才执行合并。
- 合并后单元格垂直居中、水平居中。
- 其他字段不合并，确保每一行仍代表一条明确价格记录。

示例：

```text
OpenAI   openai   gpt-4.1       standard   default
         openai   gpt-4.1-mini  standard   default
         azure    gpt-4.1       standard   default
         azure    gpt-4.1-mini  standard   default
Claude   anthropic claude-sonnet standard   default
         aws       claude-sonnet standard   default
```

在 Excel 中，`OpenAI` 会跨前四行合并；`openai` 和 `azure` 各跨两行合并；`Claude` 跨两行合并。

### 样式规则

- 表头加粗，使用浅色底纹。
- 冻结首行。
- 开启筛选。
- 价格字段使用数字格式，空值保持空白。
- 日期字段保持文本格式，避免 Excel 自动改写日期。
- 所有列根据内容设置合理宽度，长 URL 可以换行。

## 命令行设计

第一版提供一个主命令：

```bash
llm-pricing collect \
  --config configs/pricing_sources.yaml \
  --output output/llm_pricing_2026-06-23_090000.xlsx
```

参数：

- `--config`：配置文件路径，默认 `configs/pricing_sources.yaml`。
- `--output`：输出 Excel 路径；不传时自动生成时间戳文件名。
- `--only-vendor`：只采集指定品牌，便于调试。
- `--only-channel`：只采集指定渠道，便于调试。
- `--fail-fast`：某个渠道失败时立即退出；默认继续采集其他渠道并在最后汇总失败。

## 错误处理

- 配置文件缺失或结构错误：直接失败并输出具体字段路径。
- 未注册 collector：直接失败并提示 collector 名称。
- 单个渠道采集失败：默认记录错误并继续其他渠道；最终退出码为非零。
- 必填字段缺失：记录具体品牌、渠道、模型和字段名。
- 价格字段全为空：记录为校验失败，因为每条价格行至少需要一个适用价格字段。
- Excel 合并范围异常：导出失败，避免生成结构错误的文件。

## 日志设计

日志输出到控制台，后续可增加文件日志。

每次运行记录：

- 使用的配置文件路径。
- 启用的品牌和渠道数量。
- 每个渠道的开始时间、结束时间、采集行数。
- 分页 API 的页码、游标和每页记录数。
- 字段校验失败详情。
- 最终 Excel 输出路径。

## 测试策略

第一版测试重点覆盖公共逻辑，不依赖真实官网网络。

- 配置测试：校验合法配置、缺失字段、禁用渠道、未知 collector。
- 数据模型测试：校验必填字段、枚举、价格字段空值规则。
- Excel 导出测试：校验列顺序、空价格字段保持空白、`vendor_name` 和 `channel_name` 合并范围正确。
- 分页采集测试：用假 API 响应验证多页、空页、异常页和最大页数保护。
- Collector 单元测试：用保存的 HTML/API fixture 验证解析结果。

真实官网请求作为手动集成测试或定时冒烟测试，不作为普通单元测试的硬依赖。

## 版本历史取舍

需求文档包含历史价格管理字段 `is_history`。由于第一版不落库，工具无法自动知道上一版价格是否已失效。

第一版处理方式：

- 每次采集生成当前快照。
- 所有新采集行默认 `is_history = 0`。
- 用户通过保留历史 Excel 文件完成文件级归档。

后续增强方式：

- 增加 `--compare previous.xlsx` 参数。
- 读取上一版 Excel，与本次采集结果按品牌、渠道、模型、计费方式、阶梯、流量类型做差异比较。
- 价格变化时，在新 Excel 中保留旧行并标记 `is_history = 1`，新行标记 `is_history = 0`。

该增强不进入第一版范围，但当前字段设计和 Excel 结构会为它保留扩展空间。

## 关键架构决策

### ADR-001：不使用数据库，直接生成 Excel

状态：已接受。

背景：用户明确要求“也不要落库，我当场查询完就落 Excel 里”。

决策：第一版不引入数据库。运行时采集官方价格，内存中生成标准价格行，校验后直接写入 Excel。

后果：

- 正面：实现轻量，部署简单，符合实际交付方式。
- 负面：无法天然支持跨次运行的历史价格自动管理。
- 缓解：通过输出文件归档和后续 `--compare previous.xlsx` 增强补足历史能力。

### ADR-002：品牌与渠道价格网页配置化

状态：已接受。

背景：不同品牌可能有多个渠道，同一渠道价格网页也可能变化。用户要求品牌和渠道的价格网页维护在配置文件里。

决策：使用 `configs/pricing_sources.yaml` 维护品牌、渠道、价格网页、collector 和启用状态。

后果：

- 正面：新增或修改价格网页时无需改公共流程代码。
- 负面：配置错误会直接影响采集结果。
- 缓解：启动时做配置结构校验，并在日志中输出启用的品牌、渠道和 URL。

### ADR-003：使用品牌 + 渠道级插件式 Collector

状态：已接受。

背景：不同官网价格页结构差异很大；同一品牌在不同渠道的模型命名、价格单位、分页方式和计费规则也可能不同。用户明确要求每个品牌的每个渠道都有单独 collector，文件多可以接受。

决策：每个品牌 + 渠道使用独立 collector，实现统一接口并输出 `PriceRecord`。例如 OpenAI 官网和 Azure OpenAI 分别使用 `openai_openai` 与 `openai_azure`，Anthropic 官网和 AWS Bedrock 分别使用 `anthropic_anthropic` 与 `anthropic_aws`。

后果：

- 正面：解析逻辑隔离，测试粒度清楚，渠道差异不会污染同品牌其他 collector。
- 负面：初始结构比单脚本复杂。
- 缓解：把重复代码沉淀到 `parsers`、HTTP 工具和分页工具中，但配置入口仍保持品牌 + 渠道级 collector。

## 第一版范围

第一版包含：

- Python CLI 项目骨架。
- `configs/pricing_sources.yaml` 配置文件。
- 标准数据模型。
- 配置读取和校验。
- Collector 接口和注册表。
- 至少两个可测试的品牌 + 渠道 collector 示例。
- Excel 导出器。
- `vendor_name` 和 `channel_name` 合并单元格。
- 分页 API 公共测试样例。
- 单元测试。

第一版不包含：

- 数据库存储。
- 查询 API。
- 管理后台。
- 自动汇率换算。
- 完整自动历史价格合并。
- 所有品牌的一次性全覆盖采集实现。

## 自检结果

- 未保留未决事项或临时占位内容。
- 架构与用户确认的边界一致：不落库，直接生成 Excel。
- 已明确品牌、渠道和价格网页由配置文件维护。
- 已明确 Excel 中 `vendor_name` 和 `channel_name` 的合并单元格规则。
- 已明确分页 API 从第一版开始实现分页。
- 已说明不落库对 `is_history` 的影响和后续扩展路径。
