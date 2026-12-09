"""Unit and endpoint tests for the Bhashini multilingual voice/text helper."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.bhashini import (
    DEFAULT_ASR_HI_SERVICE_ID,
    DEFAULT_NMT_SERVICE_ID,
    DEFAULT_TTS_EN_SERVICE_ID,
    DEFAULT_TTS_INDO_ARYAN_SERVICE_ID,
    VoiceSynthesizeRequest,
    VoiceTranslateRequest,
    synthesize_speech,
    translate_alert,
)
from app.main import app

client = TestClient(app)


def test_localized_templates_for_hi_mr_en() -> None:
    hi = translate_alert(
        VoiceTranslateRequest(
            target_language="hi",
            action="QUARANTINE_BANK_CHANGE",
            invoice_id="INV-9004",
            supplier_name="Navrang Masale",
            amount=6200.0,
        )
    )
    mr = translate_alert(
        VoiceTranslateRequest(
            target_language="mr",
            action="PAY",
            invoice_id="INV-9002",
            supplier_name="Mahalaxmi Dairy & Agro",
            amount=2800.0,
        )
    )
    en = translate_alert(
        VoiceTranslateRequest(
            target_language="en",
            action="BLOCK_DUPLICATE",
            invoice_id="INV-9001",
            supplier_name="Shree Ganesh Kirana",
            amount=4500.0,
        )
    )

    assert hi.provider == "local_template"
    assert "INV-9004" in hi.localized_text
    assert "बैंक खाता" in hi.localized_text

    assert mr.provider == "local_template"
    assert "INV-9002" in mr.localized_text
    assert "पेमेंट" in mr.localized_text

    assert en.provider == "local_template"
    assert "Blocked duplicate" in en.localized_text


def test_voice_translate_endpoint() -> None:
    resp = client.post(
        "/api/voice/translate",
        json={
            "target_language": "hi",
            "action": "HOLD_BUDGET_LIMIT",
            "invoice_id": "INV-9005",
            "supplier_name": "Shree Ganesh Kirana",
            "amount": 8500.0,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["target_language"] == "hi"
    assert "INV-9005" in body["localized_text"]


def test_bhashini_nmt_payload_includes_service_id(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, data: dict[str, Any]) -> None:
            self._raw = json.dumps(data).encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._raw

    def _fake_urlopen(req: Any, timeout: int = 12) -> _FakeResp:
        del timeout
        body = json.loads(req.data.decode("utf-8"))
        captured.append(body)
        return _FakeResp(
            {"pipelineResponse": [{"taskType": "translation", "output": [{"target": "भुगतान स्वीकृत"}]}]}
        )

    monkeypatch.setenv("BHASHINI_API_KEY", "test-dhruva-key-123456")
    monkeypatch.delenv("BHASHINI_USER_ID", raising=False)
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    res = translate_alert(VoiceTranslateRequest(target_language="hi", text="Payment approved"))
    assert res.provider == "bhashini_api"
    assert res.localized_text == "भुगतान स्वीकृत"
    assert captured[0]["pipelineTasks"][0]["config"]["serviceId"] == DEFAULT_NMT_SERVICE_ID


def test_voice_speak_endpoint_fallback_and_bhashini_tts(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Offline fallback when BHASHINI_API_KEY is missing
    monkeypatch.delenv("BHASHINI_API_KEY", raising=False)
    fallback_resp = client.post(
        "/api/voice/speak",
        json={"target_language": "mr", "text": "पेमेंट मंजूर झाले आहे."},
    )
    assert fallback_resp.status_code == 200
    assert fallback_resp.json()["provider"] == "browser_fallback"
    assert fallback_resp.json()["audio_base64"] is None

    # 2. Live Bhashini TTS with mocked pipeline response (chaining NMT + Indo-Aryan TTS for non-Devanagari MR)
    captured: list[dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, data: dict[str, Any]) -> None:
            self._raw = json.dumps(data).encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._raw

    def _fake_urlopen(req: Any, timeout: int = 12) -> _FakeResp:
        del timeout
        body = json.loads(req.data.decode("utf-8"))
        captured.append(body)
        return _FakeResp(
            {
                "pipelineResponse": [
                    {"taskType": "translation", "output": [{"target": "पेमेंट मंजूर"}]},
                    {"taskType": "tts", "audio": [{"audioContent": "UklGRg=="}]},
                ]
            }
        )

    monkeypatch.setenv("BHASHINI_API_KEY", "test-dhruva-key-123456")
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    mr_resp = client.post(
        "/api/voice/speak",
        json={"target_language": "mr", "text": "Payment approved"},
    )
    assert mr_resp.status_code == 200
    mr_body = mr_resp.json()
    assert mr_body["provider"] == "bhashini_api"
    assert mr_body["audio_base64"] == "UklGRg=="
    assert mr_body["spoken_text"] == "पेमेंट मंजूर"
    assert mr_body["service_id"] == DEFAULT_TTS_INDO_ARYAN_SERVICE_ID
    assert [t["taskType"] for t in captured[0]["pipelineTasks"]] == ["translation", "tts"]

    # 3. English TTS uses misc serviceId directly without NMT
    en_res = synthesize_speech(VoiceSynthesizeRequest(target_language="en", text="Payment approved"))
    assert en_res.provider == "bhashini_api"
    assert en_res.service_id == DEFAULT_TTS_EN_SERVICE_ID
    assert [t["taskType"] for t in captured[1]["pipelineTasks"]] == ["tts"]


def test_voice_transcribe_endpoint_fallback_and_bhashini_asr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Offline fallback when BHASHINI_API_KEY is missing
    monkeypatch.delenv("BHASHINI_API_KEY", raising=False)
    fallback_resp = client.post(
        "/api/voice/transcribe",
        json={"source_language": "hi", "audio_base64": "UklGRg==", "audio_format": "wav"},
    )
    assert fallback_resp.status_code == 200
    assert fallback_resp.json()["provider"] == "browser_fallback"
    assert fallback_resp.json()["transcript"] == ""

    # 2. Live Bhashini ASR with mocked pipeline response
    captured: list[dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, data: dict[str, Any]) -> None:
            self._raw = json.dumps(data).encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._raw

    def _fake_urlopen(req: Any, timeout: int = 12) -> _FakeResp:
        del timeout
        body = json.loads(req.data.decode("utf-8"))
        captured.append(body)
        return _FakeResp(
            {"pipelineResponse": [{"taskType": "asr", "output": [{"source": "बजट और नकद बैलेंस बताओ"}]}]}
        )

    monkeypatch.setenv("BHASHINI_API_KEY", "test-dhruva-key-123456")
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    asr_resp = client.post(
        "/api/voice/transcribe",
        json={"source_language": "hi", "audio_base64": "UklGRg==", "audio_format": "wav"},
    )
    assert asr_resp.status_code == 200
    body = asr_resp.json()
    assert body["provider"] == "bhashini_api"
    assert body["transcript"] == "बजट और नकद बैलेंस बताओ"
    assert body["service_id"] == DEFAULT_ASR_HI_SERVICE_ID
    assert captured[0]["pipelineTasks"][0]["taskType"] == "asr"

    # 3. Oversized audio_base64 payload is rejected with 422
    oversized = client.post(
        "/api/voice/transcribe",
        json={"source_language": "hi", "audio_base64": "A" * 4_000_001, "audio_format": "wav"},
    )
    assert oversized.status_code == 422
