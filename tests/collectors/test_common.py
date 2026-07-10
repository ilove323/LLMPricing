from llm_pricing.collectors.common import infer_model_type


def test_infer_model_type_recognizes_reasoning_and_text_models() -> None:
    assert infer_model_type("o4-mini") == "编码推理"
    assert infer_model_type("gpt-oss-120b") == "编码推理"
    assert infer_model_type("GPT OSS 20B") == "编码推理"
    assert infer_model_type("GPT OSS Safeguard 20B") == "生文"
    assert infer_model_type("GPT-3.5-Turbo (16K)") == "生文"


def test_infer_model_type_recognizes_dedicated_audio_models() -> None:
    assert infer_model_type("GPT-4o-mini-TTS-2025-12-15") == "音频"
    assert infer_model_type("GPT-4o-Transcribe") == "音频"
    assert infer_model_type("GPT-Realtime-Whisper") == "音频"
    assert infer_model_type("GPT-Realtime-Translate") == "音频"
    assert infer_model_type("GPT-Realtime-2") == "多模态"
