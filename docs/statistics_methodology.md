# POC 统计口径说明

本文说明最终 Excel `数据POC方案` 工作表的计算口径。统计对象是本次导出的标准化
`PriceRecord`，依据 `大模型官方价格数据POC.xlsx` 的文字说明。

## 1. 统计对象

处理顺序：

1. 读取 `configs/pricing_sources.yaml` 中全部启用渠道。
2. 并发执行品牌/渠道 collector。
3. 可选读取 `--previous-excel` 并合并历史版本。
4. 校验字段、价格关系和唯一性。
5. 将通过校验的记录交给 Excel 导出器。

POC 覆盖指标只统计第 5 步中 `is_history=0` 的当前记录，历史记录只在价格明细中保留，
不会重复增加覆盖数。

## 2. 历史合并对统计的影响

- 不传上一份 Excel：全部记录 `is_history=0`。
- 身份和价格未变化：当前行继续为 `0`，沿用上一份 `effective_date`。
- 同一身份调价：旧行写 `1`，新行写 `0`。
- 上一份存在、本次消失：旧行写 `1`。

沿用未调价记录的生效日期，可以避免每次全量采集都把存量模型错误计入“最近 1 个月”。

## 3. 指标公式

| 指标 | 公式 | 说明 |
| --- | --- | --- |
| 覆盖模型数 | `COUNT(DISTINCT model_name)` | 对当前记录按完整模型名去重 |
| 覆盖厂商数 | `COUNT(DISTINCT vendor_name)` | 对当前记录按厂商名去重 |
| 覆盖渠道数 | `COUNT(DISTINCT channel_name)` | 对渠道名去重，不按厂商+渠道组合；多个品牌的 `aws` 只计一次 |
| 最近1个月新采集模型数 | `COUNT(DISTINCT model_name WHERE effective_date >= today-30d)` | 日期格式错误的记录在前置校验中已失败；官网无日期时使用首次发现日 |
| 核心字段非空率 | 当前记录的 18 个核心字段填充数 / `记录数*18` | 价格核心字段按 POC 的“计费项至少一个有值即为 100%”规则成组计算 |
| 运维修复时长 | 留空 | 需要生产故障开始和恢复记录，单次价格采集无法计算 |
| 种子抽样 | 留空 | 采购方从 `样本示例` 的 Gemini 全渠道记录中抽样并填写结果 |

## 4. 核心字段非空率

POC 核心字段共 18 个：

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
currency
website_url
effective_date
is_history
```

非价格字段逐字段检查非空。

7 个价格核心字段按一组处理：只要该记录任一合法价格字段有值，包括视频、图片、音频、
音乐、订阅、调用、积分等扩展价格字段，则这 7 个价格核心字段在 POC 非空率统计中都计为
已填充。这完全对应原 POC 备注“计费项几个字段至少有一个有值即为 100%”。

如果逐个 token 字段扣分，合法的图片、视频、音乐和订阅记录会被错误判为缺失，因此不能
采用普通逐列非空率。

## 5. 当前首份快照

`output/llm_pricing.xlsx` 在 2026-07-10 的核验结果：

| 项目 | 值 |
| --- | ---: |
| 明细记录数 | 1137 |
| 明细列数 | 31 |
| POC 原始列 | 前 26 列 |
| 扩展价格列 | 后 5 列 |
| 覆盖模型数 | 355 |
| 覆盖厂商数 | 13 |
| 覆盖渠道数 | 15 |
| 最近 1 个月新采集模型数 | 355 |
| 核心字段非空率 | 100.00% |
| Gemini 样本记录 | 143 |

首份快照没有上一份 Excel，大多数官网也不公开历史生效日，因此其首次发现日为运行日，
“最近 1 个月”接近全部覆盖模型是预期结果。连续定时运行并持续传入稳定 Excel 后，该指标
才具有真实的新增跟踪意义。
