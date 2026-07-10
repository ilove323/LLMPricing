from datetime import datetime

from llm_pricing.collectors.google_vertexai import GoogleVertexAICollector
from llm_pricing.models import ChannelSource, RunContext

GOOGLE_CLOUD_GEMINI_HTML = """
<html><body>
  <h2>Gemini 3</h2>
  <h3>标准</h3>
  <table>
    <tr>
      <th>模型</th><th>类型</th>
      <th>价格（/100 万个 token）&lt;= 20 万个输入 token</th>
      <th>价格（/100 万个 token）&gt; 20 万个输入 token</th>
      <th>价格（/100 万个 token）&lt;= 20 万个 缓存 输入 token</th>
      <th>价格（/100 万个 token）&gt; 20 万个 缓存 输入 token</th>
    </tr>
    <tr><td>Gemini 3.5 Flash</td></tr>
    <tr>
      <td>输入（文本、图片、视频、音频）</td>
      <td>$1.50（全球） $1.65（非全球）</td>
      <td>$2.50（全球） $2.75（非全球）</td>
      <td>$0.15（全球） $0.165（非全球）</td>
      <td>$0.25（全球） $0.275（非全球）</td>
    </tr>
    <tr>
      <td>文本输出（回答和推理）</td>
      <td>9.00 美元（全球） 9.90 美元（非全球）</td>
      <td>12.00 美元（全球） 13.20 美元（非全球）</td>
      <td>不适用</td><td>不适用</td>
    </tr>
  </table>
  <h3>优先级</h3>
  <table>
    <tr>
      <th>模型</th><th>类型</th>
      <th>价格（/100 万个 token）&lt;= 20 万个输入 token（优先级）</th>
      <th>价格（/100 万个 token）&gt; 20 万个输入 token（优先级）</th>
    </tr>
    <tr><td>Gemini 3 Pro 预览版</td></tr>
    <tr><td>输入（文本、图片、视频、音频）</td><td>$3.6</td><td>$7.2</td></tr>
    <tr><td>文本输出（回答和推理）</td><td>$21.6</td><td>$32.4</td></tr>
  </table>
</body></html>
"""


def test_google_vertexai_collector_parses_cloud_gemini_token_tables(monkeypatch) -> None:
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: GOOGLE_CLOUD_GEMINI_HTML,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())

    global_short = next(
        record
        for record in records
        if record.model_name == "Gemini 3.5 Flash"
        and record.bill_condition == "全球; 输入tokens<=200k"
    )
    non_global_short = next(
        record
        for record in records
        if record.model_name == "Gemini 3.5 Flash"
        and record.bill_condition == "非全球; 输入tokens<=200k"
    )
    priority_long = next(
        record
        for record in records
        if record.model_name == "Gemini 3 Pro 预览版"
        and record.traffic_type == "priority"
        and record.bill_condition == "输入tokens>200k"
    )

    assert global_short.channel_name == "vertexai"
    assert global_short.input_token_price == 1.5
    assert global_short.output_token_price == 9.0
    assert global_short.cache_read_price == 0.15
    assert non_global_short.input_token_price == 1.65
    assert non_global_short.output_token_price == 9.9
    assert non_global_short.cache_read_price == 0.165
    assert priority_long.input_token_price == 7.2
    assert priority_long.output_token_price == 32.4
    assert all("_" not in record.bill_condition for record in records)


def test_google_vertexai_collector_parses_token_and_batch_columns(monkeypatch) -> None:
    html = """
<html><body>
  <h3>基于 token 的定价</h3>
  <table>
    <tr><th>模型</th><th>类型</th><th>价格</th><th>使用 Batch API 的价格</th></tr>
    <tr><td>Gemini Embedding 001</td></tr>
    <tr><td>100 万个输入 token</td><td>$0.15</td><td>$0.075</td></tr>
    <tr><td>100 万个输入音频 token</td><td>$1.00</td><td>$0.50</td></tr>
    <tr><td>100 万个输出文本 token</td><td>$0.60</td><td>$0.30</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())

    standard = next(record for record in records if record.traffic_type == "standard")
    batch = next(record for record in records if record.traffic_type == "batch")
    assert standard.model_name == "Gemini Embedding 001"
    assert standard.model_type == "向量"
    assert standard.input_token_price == 0.15
    assert standard.input_audio_price == 1.0
    assert standard.output_token_price == 0.6
    assert batch.input_token_price == 0.075
    assert batch.input_audio_price == 0.5
    assert batch.output_token_price == 0.3


def test_google_vertexai_collector_keeps_image_output_separate_from_token_records(
    monkeypatch,
) -> None:
    html = """
<html><body>
  <h3>基于 token 的定价</h3>
  <table>
    <tr><th>模型</th><th>类型</th><th>价格</th><th>使用 Batch API 的价格</th></tr>
    <tr><td>Gemini 2.0 Flash 图片生成</td></tr>
    <tr><td>100 万个输入 token</td><td>$0.15</td><td>$0.075</td></tr>
    <tr><td>100 万个输出文本 token</td><td>$0.60</td><td>$0.30</td></tr>
    <tr><td>图片输出（每张）</td><td>$0.04</td><td>$0.02</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())

    token_record = next(
        record
        for record in records
        if record.bill_type == "按输入输出tokens(百万)"
        and record.traffic_type == "standard"
    )
    image_record = next(
        record
        for record in records
        if record.bill_type == "按图片生成数量(张)"
        and record.traffic_type == "standard"
    )
    assert token_record.output_token_price == 0.6
    assert token_record.image_gen_price is None
    assert image_record.model_type == "生图"
    assert image_record.image_gen_price == 0.04
    assert image_record.output_token_price is None


def test_google_vertexai_collector_skips_modality_reference_tables(monkeypatch) -> None:
    html = """
<html><body>
  <section><h3 data-text="基于 token 的定价">基于 token 的定价</h3>
  <table>
    <tr><th>模型</th><th>类型</th><th>价格</th><th>使用 Batch API 的价格</th></tr>
    <tr><td>Gemini 2.0 Flash</td></tr>
    <tr><td>100 万个输入 token</td><td>$0.15</td><td>$0.075</td></tr>
    <tr><td>100 万个输出文本 token</td><td>$0.60</td><td>$0.30</td></tr>
  </table></section>
  <section><h3 data-text="基于模式的定价">基于模式的定价</h3>
  <p>以下模态价格仅供参考，基于平均用例。实际结算将仅基于词元。</p>
  <table>
    <tr><th>模型</th><th>类型</th><th>价格</th><th>使用 Batch API 的价格</th></tr>
    <tr><td>Gemini 2.0 Flash</td></tr>
    <tr><td>输入视频（美元/秒）</td><td>$0.0000387</td><td>$0.00001935</td></tr>
    <tr><td>输出文本（美元/百万字符）</td><td>$0.15</td><td>$0.075</td></tr>
  </table></section>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())

    assert len(records) == 2
    assert {record.traffic_type for record in records} == {"standard", "batch"}
    assert all(record.input_token_price in {0.15, 0.075} for record in records)


def test_google_vertexai_collector_keeps_flex_traffic_type(monkeypatch) -> None:
    html = """
<html><body>
  <h3>灵活</h3>
  <table>
    <tr><th>模型</th><th>类型</th><th>价格</th><th>使用 Batch API 的价格</th></tr>
    <tr><td>Gemini 2.5 Flash</td></tr>
    <tr><td>100 万个输入 token</td><td>$0.15</td><td></td></tr>
    <tr><td>100 万个输出文本 token</td><td>$0.60</td><td></td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())

    assert {record.traffic_type for record in records} == {"flex"}


def test_google_vertexai_collector_parses_gemma_imagen_veo_and_lyria(
    monkeypatch,
) -> None:
    html = """
<html><body>
  <h3>Gemma</h3>
  <table>
    <tr><th>模型</th><th>价格</th></tr>
    <tr>
      <td>Gemma 4 26B</td>
      <td>输入：$0.15 / 百万个 token 输出：$0.60 / 百万个 token
          缓存命中：$0.015 / 百万个 token</td>
    </tr>
  </table>
  <h3>Imagen</h3>
  <table>
    <tr><th>型号</th><th>功能</th><th>说明</th><th>输入</th><th>输出</th><th>价格</th></tr>
    <tr>
      <td>Imagen 4</td><td>图片生成</td><td>生成图片</td><td>文本提示</td>
      <td>图片</td><td>每张图片 $0.04</td>
    </tr>
    <tr>
      <td>Imagen 4</td><td>提升</td><td>提升到 4K</td><td>图片</td>
      <td>图片</td><td>每张图片 $0.06</td>
    </tr>
  </table>
  <h3>Veo</h3>
  <table>
    <tr><th>模型</th><th>功能</th><th>说明</th><th>输入</th><th>输出</th><th>输出分辨率</th><th>价格</th></tr>
    <tr>
      <td rowspan="4">Veo 3.1</td><td rowspan="2">生成视频 + 音频</td>
      <td rowspan="2">同步添加语音/音效</td><td rowspan="2">文本/图片提示</td>
      <td rowspan="2">视频 + 音频</td><td>720p、1080p</td><td>每秒 0.40 美元</td>
    </tr>
    <tr><td>4000</td><td>$0.60/秒</td></tr>
    <tr>
      <td rowspan="2">视频生成</td><td rowspan="2">生成视频</td>
      <td rowspan="2">文本/图片提示</td><td rowspan="2">视频</td>
      <td>720p、1080p</td><td>$0.20/秒</td>
    </tr>
    <tr><td>4000</td><td>每秒 0.40 美元</td></tr>
  </table>
  <h3>Lyria</h3>
  <table>
    <tr><th>模型</th><th>功能</th><th>说明</th><th>输入</th><th>输出</th><th>价格</th></tr>
    <tr>
      <td>Lyria 3 Pro</td><td>生成完整歌曲</td><td>最长 3 分钟</td>
      <td>文字、图片</td><td>完整歌曲</td><td>每首完整歌曲 $0.08</td>
    </tr>
    <tr>
      <td>Lyria 2</td><td>音乐生成</td><td>生成音乐</td>
      <td>文本提示</td><td>音乐</td><td>每 30 秒 $0.06</td>
    </tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())
    by_key = {
        (record.model_name, record.bill_condition, record.bill_type): record
        for record in records
    }

    gemma = next(record for record in records if record.model_name == "Gemma 4 26B")
    assert gemma.model_type == "生文"
    assert (gemma.input_token_price, gemma.output_token_price, gemma.cache_read_price) == (
        0.15,
        0.6,
        0.015,
    )
    assert by_key[("Imagen 4", "图片生成; 生成图片", "按图片生成数量(张)")].image_gen_price == 0.04
    assert by_key[("Imagen 4", "提升; 提升到 4K", "按图片生成数量(张)")].image_gen_price == 0.06
    veo_audio = by_key[("Veo 3.1 4K", "生成视频 + 音频; 视频 + 音频", "按视频生成时长(秒)")]
    veo_silent = by_key[("Veo 3.1 4K", "视频生成; 视频", "按视频生成时长(秒)")]
    assert veo_audio.video_duration_price == 0.6
    assert veo_silent.video_duration_price == 0.4
    lyria_3_pro = by_key[
        ("Lyria 3 Pro", "生成完整歌曲; 最长 3 分钟", "按音乐生成数量(首)")
    ]
    assert lyria_3_pro.music_count_price == 0.08
    lyria_2 = by_key[("Lyria 2", "音乐生成; 生成音乐", "按音乐生成时长(30秒)")]
    assert lyria_2.music_duration_price == 0.06


def test_google_vertexai_collector_parses_agent_and_embedding_prices(
    monkeypatch,
) -> None:
    html = """
<html><body>
  <h3>代理</h3>
  <table>
    <tr>
      <th>模型</th><th>类型</th><th>价格（/100 万个词元）</th>
      <th>价格（/百万个缓存输入 token）</th>
    </tr>
    <tr><td>Gemini Deep Research 智能体</td><td>输入（文本）</td><td>$2</td><td>$0.2</td></tr>
    <tr><td>文本输出（回答和推理）</td><td>$12</td><td>不适用</td></tr>
  </table>
  <h3>了解 AI 应用的嵌入费用</h3>
  <table>
    <tr><th>型号</th><th>类型</th><th>区域</th><th>每 1,000 个输入 token 的价格</th></tr>
    <tr>
      <td>Gemini Embedding</td><td>输入</td><td>全球</td>
      <td>在线请求：$0.00015 批量请求：$0.00012</td>
    </tr>
    <tr><td>输出</td><td>Global</td><td>在线请求：免费 批量请求：免费</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.google_vertexai.fetch_text",
        lambda url, timeout_seconds: html,
    )

    records = GoogleVertexAICollector().collect(_source(), _context())
    by_key = {(record.model_name, record.traffic_type): record for record in records}

    agent = by_key[("Gemini Deep Research 智能体", "standard")]
    assert agent.input_token_price == 2.0
    assert agent.output_token_price == 12.0
    assert agent.cache_read_price == 0.2
    embedding = by_key[("Gemini Embedding", "standard")]
    embedding_batch = by_key[("Gemini Embedding", "batch")]
    assert embedding.model_type == "向量"
    assert embedding.input_token_price == 0.15
    assert embedding_batch.input_token_price == 0.12
    assert embedding.bill_condition == "区域: 全球"


def _source() -> ChannelSource:
    return ChannelSource(
        vendor_name="Google",
        default_currency="USD",
        channel_name="vertexai",
        website_url="https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing?hl=zh-cn",
        collector="google_vertexai",
    )


def _context() -> RunContext:
    return RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))
