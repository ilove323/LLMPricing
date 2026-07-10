from datetime import datetime

from llm_pricing.collectors.glm_glm import GLMGLMCollector
from llm_pricing.models import ChannelSource, RunContext


def test_glm_collector_parses_token_image_video_and_audio_prices(monkeypatch) -> None:
    html = """
<html><body>
  <h3>文本模型</h3>
  <table>
    <tr>
      <th>模型</th><th>上下文</th><th>输入单价</th>
      <th>输出单价</th><th>缓存存储</th><th>缓存读取</th>
    </tr>
    <tr>
      <td>GLM-5.2</td><td>1M</td><td>8元</td><td>28元</td>
      <td>限时免费</td><td>2元</td>
    </tr>
  </table>
  <h3>视觉模型</h3>
  <table>
    <tr>
      <th>模型</th><th>上下文</th><th>输入单价</th>
      <th>输出单价</th><th>缓存存储</th><th>缓存读取</th>
    </tr>
    <tr>
      <td>GLM-5V-Turbo</td><td>1M</td><td>1.2元</td><td>4元</td>
      <td>限时免费</td><td>0.24元</td>
    </tr>
  </table>
  <h3>图像模型</h3>
  <table>
    <tr><th>模型</th><th>价格</th></tr>
    <tr><td>GLM-Image</td><td>0.1元/张</td></tr>
  </table>
  <h3>视频模型</h3>
  <table>
    <tr><th>模型</th><th>价格</th></tr>
    <tr><td>CogVideoX-3</td><td>1.5元/条</td></tr>
  </table>
  <h3>音频模型</h3>
  <table>
    <tr><th>模型</th><th>价格</th></tr>
    <tr><td>GLM-ASR-2512</td><td>0.02元/分钟</td></tr>
  </table>
</body></html>
"""
    monkeypatch.setattr(
        "llm_pricing.collectors.glm_glm.fetch_text",
        lambda url, timeout_seconds: html,
    )
    source = ChannelSource(
        vendor_name="GLM",
        default_currency="CNY",
        channel_name="glm",
        website_url="https://open.bigmodel.cn/pricing",
        collector="glm_glm",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GLMGLMCollector().collect(source, context)

    text = next(record for record in records if record.model_name == "GLM-5.2")
    vision = next(record for record in records if record.model_name == "GLM-5V-Turbo")
    image = next(record for record in records if record.model_name == "GLM-Image")
    video = next(record for record in records if record.model_name == "CogVideoX-3")
    audio = next(record for record in records if record.model_name == "GLM-ASR-2512")
    assert text.model_type == "生文"
    assert text.input_token_price == 8
    assert text.cache_read_price == 2
    assert text.cache_creation_price == 0
    assert text.output_token_price == 28
    assert vision.model_type == "多模态"
    assert vision.output_token_price == 4.0
    assert image.model_type == "生图"
    assert image.image_gen_price == 0.1
    assert video.video_count_price == 1.5
    assert audio.audio_duration_price == 0.02


def test_glm_collector_discovers_current_pricing_js_bundle(monkeypatch) -> None:
    html = """
<html><body>
  <script src="/js/runtime.111.js"></script>
  <script src="/js/app.current-hash.js"></script>
</body></html>
"""
    bundle = """
{name:"ASwiper",text:"GLM-5.2 是面向长任务时代的旗舰模型。",modelList:[
  {
    name:"GLM-5.2",rowspan:1,intro:"新品",introType:"new",upDownText:["1M"],
    inPrice:["8元"],outPrice:["28元"],storage:"限时免费",hit:["2元"],decode:""
  },
  {
    name:"GLM-5.1",rowspan:2,intro:"新品",introType:"",
    upDownText:["输入长度 [0, 32)"],inPrice:["6元"],outPrice:["24元"],
    storage:"限时免费",hit:["1.3元"],decode:""
  },
  {
    name:"",intro:"",upDownText:["输入长度 [32+)"],inPrice:["8元"],
    outPrice:["28元"],storage:"限时免费",hit:["2元"],decode:""
  }
]}
"""
    fetched_urls: list[str] = []

    def fake_fetch(url: str, timeout_seconds: float) -> str:
        fetched_urls.append(url)
        if url == "https://open.bigmodel.cn/pricing":
            return html
        if url == "https://open.bigmodel.cn/js/app.current-hash.js":
            return bundle
        return ""

    monkeypatch.setattr("llm_pricing.collectors.glm_glm.fetch_text", fake_fetch)
    source = ChannelSource(
        vendor_name="GLM",
        default_currency="CNY",
        channel_name="glm",
        website_url="https://open.bigmodel.cn/pricing",
        collector="glm_glm",
    )
    context = RunContext(update_time=datetime(2026, 6, 23, 9, 0, 0))

    records = GLMGLMCollector().collect(source, context)

    assert fetched_urls == [
        "https://open.bigmodel.cn/pricing",
        "https://open.bigmodel.cn/js/app.current-hash.js",
    ]
    by_key = {(record.model_name, record.bill_condition): record for record in records}
    glm_52 = by_key[("GLM-5.2", "输入tokens<=1000000")]
    glm_51_short = by_key[("GLM-5.1", "输入tokens>=0且<32000")]
    glm_51_long = by_key[("GLM-5.1", "输入tokens>=32000")]
    assert glm_52.input_token_price == 8
    assert glm_52.output_token_price == 28
    assert glm_52.cache_read_price == 2
    assert glm_52.cache_creation_price == 0
    assert glm_51_short.input_token_price == 6
    assert glm_51_long.output_token_price == 28
