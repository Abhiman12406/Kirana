"""Bhashini multilingual translation/voice helper with local EN/HI/MR template fallback."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models import LanguageCode, PolicyAction

BHASHINI_PIPELINE_URL = "https://dhruva-api.bhashini.gov.in/services/inference/pipeline"
DEFAULT_NMT_SERVICE_ID = "ai4bharat/indictrans-v2-all-gpu--t4"
DEFAULT_TTS_INDO_ARYAN_SERVICE_ID = "ai4bharat/indic-tts-coqui-indo_aryan-gpu--t4"
DEFAULT_TTS_EN_SERVICE_ID = "ai4bharat/indic-tts-coqui-misc-gpu--t4"
DEFAULT_ASR_HI_SERVICE_ID = "ai4bharat/conformer-hi-gpu--t4"
DEFAULT_ASR_MR_SERVICE_ID = "ai4bharat/conformer-multilingual-indo_aryan-gpu--t4"
DEFAULT_ASR_EN_SERVICE_ID = "ai4bharat/whisper-medium-en--gpu--t4"


class VoiceTranslateRequest(BaseModel):
    """Request to localize an alert or arbitrary text into hi, mr, or en."""

    target_language: LanguageCode
    text: str | None = None
    action: PolicyAction | Literal["APPROVED_BY_OWNER", "REJECTED_BY_OWNER"] | None = None
    invoice_id: str | None = None
    supplier_name: str | None = None
    amount: float | None = None


class VoiceTranslateResponse(BaseModel):
    """Localized message response."""

    target_language: LanguageCode
    localized_text: str
    provider: Literal["bhashini_api", "local_template"]


class VoiceSynthesizeRequest(BaseModel):
    """Request to synthesize speech audio via Bhashini TTS for hi, mr, or en."""

    text: str = Field(min_length=1, max_length=2000)
    target_language: LanguageCode
    gender: Literal["female", "male"] = "female"


class VoiceSynthesizeResponse(BaseModel):
    """Synthesized speech response (WAV base64 from Bhashini or browser fallback signal)."""

    target_language: LanguageCode
    spoken_text: str
    audio_base64: str | None = None
    mime_type: str = "audio/wav"
    provider: Literal["bhashini_api", "browser_fallback"]
    service_id: str | None = None


class VoiceTranscribeRequest(BaseModel):
    """Request to transcribe spoken audio via Bhashini ASR for hi, mr, or en."""

    audio_base64: str = Field(min_length=1, max_length=4_000_000)
    source_language: LanguageCode = "hi"
    audio_format: Literal["wav", "webm", "mp3", "ogg"] = "wav"


class VoiceTranscribeResponse(BaseModel):
    """Transcribed speech response (Bhashini ASR or browser SpeechRecognition fallback)."""

    source_language: LanguageCode
    transcript: str
    provider: Literal["bhashini_api", "browser_fallback"]
    service_id: str | None = None


_ACTION_TEMPLATES: dict[LanguageCode, dict[str, str]] = {
    "en": {
        "PAY": "Paid ₹{amount} to {supplier} for invoice {invoice_id}.",
        "BLOCK_DUPLICATE": "Blocked duplicate invoice {invoice_id} from {supplier} (₹{amount}).",
        "FLAG_WRONG_AMOUNT": "Flagged invoice {invoice_id} from {supplier}: amount ₹{amount} does not match PO. Please review.",
        "QUARANTINE_BANK_CHANGE": "Alert! Invoice {invoice_id} from {supplier} requested a new bank account. Quarantined for your approval.",
        "HOLD_BUDGET_LIMIT": "Held invoice {invoice_id} from {supplier} (₹{amount}): weekly budget limit reached.",
        "APPROVED_BY_OWNER": "Approved and paid ₹{amount} to {supplier} for {invoice_id}.",
        "REJECTED_BY_OWNER": "Rejected invoice {invoice_id} from {supplier}. No payment sent.",
    },
    "hi": {
        "PAY": "{supplier} को बिल {invoice_id} के लिए ₹{amount} का भुगतान कर दिया गया है।",
        "BLOCK_DUPLICATE": "{supplier} का डुप्लिकेट बिल {invoice_id} (₹{amount}) रोक दिया गया है।",
        "FLAG_WRONG_AMOUNT": "{supplier} के बिल {invoice_id} (₹{amount}) की राशि PO से मेल नहीं खाती। कृपया जांचें।",
        "QUARANTINE_BANK_CHANGE": "सावधान! {supplier} के बिल {invoice_id} में नया बैंक खाता मांगा गया है। आपकी मंजूरी के लिए रोका गया है।",
        "HOLD_BUDGET_LIMIT": "{supplier} का बिल {invoice_id} (₹{amount}) साप्ताहिक बजट सीमा के कारण रोका गया है।",
        "APPROVED_BY_OWNER": "आपकी मंजूरी के बाद {supplier} को {invoice_id} के लिए ₹{amount} का भुगतान हो गया।",
        "REJECTED_BY_OWNER": "बिल {invoice_id} ({supplier}) अस्वीकार कर दिया गया। कोई भुगतान नहीं हुआ।",
    },
    "mr": {
        "PAY": "{supplier} यांना पावती {invoice_id} साठी ₹{amount} चे पेमेंट केले आहे.",
        "BLOCK_DUPLICATE": "{supplier} यांची डुप्लिकेट पावती {invoice_id} (₹{amount}) थांबवली आहे.",
        "FLAG_WRONG_AMOUNT": "{supplier} यांच्या पावती {invoice_id} (₹{amount}) ची रक्कम PO शी जुळत नाही. कृपया तपासा.",
        "QUARANTINE_BANK_CHANGE": "सावधान! {supplier} यांच्या पावती {invoice_id} मध्ये नवीन बँक खाते दिले आहे. तुमच्या मंजुरीसाठी थांबवले आहे.",
        "HOLD_BUDGET_LIMIT": "{supplier} यांची पावती {invoice_id} (₹{amount}) साप्ताहिक बजेट मर्यादेमुळे थांबवली आहे.",
        "APPROVED_BY_OWNER": "तुमच्या मंजुरीनंतर {supplier} यांना {invoice_id} साठी ₹{amount} पेमेंट केले.",
        "REJECTED_BY_OWNER": "पावती {invoice_id} ({supplier}) नाकारली. कोणतेही पेमेंट केले नाही.",
    },
}


def _get_bhashini_credentials() -> tuple[str | None, str | None]:
    api_key = os.getenv("BHASHINI_API_KEY", "").strip()
    if not api_key or "your-bhashini" in api_key:
        return None, None
    user_id = os.getenv("BHASHINI_USER_ID", "").strip()
    valid_user_id = user_id if user_id and "your-bhashini" not in user_id else None
    return api_key, valid_user_id


_ASR_SERVICE_DEFAULTS: dict[LanguageCode, tuple[str, str]] = {
    "hi": ("BHASHINI_ASR_HI_SERVICE_ID", DEFAULT_ASR_HI_SERVICE_ID),
    "mr": ("BHASHINI_ASR_MR_SERVICE_ID", DEFAULT_ASR_MR_SERVICE_ID),
    "en": ("BHASHINI_ASR_EN_SERVICE_ID", DEFAULT_ASR_EN_SERVICE_ID),
}


def _env_or_default(env_key: str, default: str) -> str:
    return os.getenv(env_key, default).strip() or default


def _get_nmt_service_id() -> str:
    return _env_or_default("BHASHINI_NMT_SERVICE_ID", DEFAULT_NMT_SERVICE_ID)


def _get_tts_service_id(target_language: LanguageCode) -> str:
    if target_language in ("hi", "mr"):
        return _env_or_default("BHASHINI_TTS_INDO_ARYAN_SERVICE_ID", DEFAULT_TTS_INDO_ARYAN_SERVICE_ID)
    return _env_or_default("BHASHINI_TTS_EN_SERVICE_ID", DEFAULT_TTS_EN_SERVICE_ID)


def _get_asr_service_id(source_language: LanguageCode) -> str:
    env_key, default = _ASR_SERVICE_DEFAULTS[source_language]
    return _env_or_default(env_key, default)


def _post_bhashini_pipeline(
    body: dict[str, Any],
    api_key: str,
    user_id: str | None = None,
) -> dict[str, Any]:
    payload = json.dumps(body).encode("utf-8")
    headers = {
        "Authorization": api_key,
        "Content-Type": "application/json",
    }
    if user_id:
        headers["userID"] = user_id

    req = urllib.request.Request(
        url=BHASHINI_PIPELINE_URL,
        data=payload,
        method="POST",
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return dict(json.loads(resp.read().decode("utf-8")))


def _call_bhashini_nmt(
    text: str,
    target_language: LanguageCode,
    api_key: str,
    user_id: str | None = None,
    source_language: LanguageCode = "en",
) -> str:
    data = _post_bhashini_pipeline(
        {
            "pipelineTasks": [
                {
                    "taskType": "translation",
                    "config": {
                        "language": {
                            "sourceLanguage": source_language,
                            "targetLanguage": target_language,
                        },
                        "serviceId": _get_nmt_service_id(),
                    },
                }
            ],
            "inputData": {"input": [{"source": text}]},
        },
        api_key=api_key,
        user_id=user_id,
    )
    return str(data["pipelineResponse"][0]["output"][0]["target"])


def _call_bhashini_tts(
    text: str,
    target_language: LanguageCode,
    api_key: str,
    user_id: str | None = None,
    gender: Literal["female", "male"] = "female",
) -> tuple[str, str, str]:
    """Run Bhashini TTS (chaining NMT first if hi/mr input contains no Devanagari)."""
    tts_service_id = _get_tts_service_id(target_language)
    has_devanagari = bool(re.search(r"[\u0900-\u097F]", text))

    tasks: list[dict[str, Any]] = []
    if target_language in ("hi", "mr") and not has_devanagari:
        tasks.append(
            {
                "taskType": "translation",
                "config": {
                    "language": {
                        "sourceLanguage": "en",
                        "targetLanguage": target_language,
                    },
                    "serviceId": _get_nmt_service_id(),
                },
            }
        )

    tasks.append(
        {
            "taskType": "tts",
            "config": {
                "language": {"sourceLanguage": target_language},
                "serviceId": tts_service_id,
                "gender": gender,
                "audioFormat": "wav",
            },
        }
    )

    data = _post_bhashini_pipeline(
        {
            "pipelineTasks": tasks,
            "inputData": {"input": [{"source": text}]},
        },
        api_key=api_key,
        user_id=user_id,
    )

    spoken_text = text
    audio_b64 = ""
    for item in data.get("pipelineResponse", []):
        if item.get("taskType") == "translation":
            outputs = item.get("output") or []
            if outputs and outputs[0].get("target"):
                spoken_text = str(outputs[0]["target"])
        elif item.get("taskType") == "tts":
            audios = item.get("audio") or []
            if audios and audios[0].get("audioContent"):
                audio_b64 = str(audios[0]["audioContent"])

    if not audio_b64:
        raise ValueError("Bhashini TTS returned empty audioContent.")

    return audio_b64, spoken_text, tts_service_id


def translate_alert(req: VoiceTranslateRequest) -> VoiceTranslateResponse:
    """Translate or format a plain-language alert into hi, mr, or en."""
    if req.action and req.action in _ACTION_TEMPLATES[req.target_language]:
        template = _ACTION_TEMPLATES[req.target_language][req.action]
        localized = template.format(
            invoice_id=req.invoice_id or "INV",
            supplier=req.supplier_name or "Supplier",
            amount=f"{req.amount:,.2f}" if req.amount is not None else "0.00",
        )
        return VoiceTranslateResponse(
            target_language=req.target_language,
            localized_text=localized,
            provider="local_template",
        )

    source_text = (req.text or "").strip()
    if not source_text:
        raise ValueError("Either 'action' or non-empty 'text' must be provided.")

    if req.target_language == "en":
        return VoiceTranslateResponse(
            target_language="en",
            localized_text=source_text,
            provider="local_template",
        )

    api_key, valid_user_id = _get_bhashini_credentials()
    if api_key:
        try:
            translated = _call_bhashini_nmt(source_text, req.target_language, api_key, valid_user_id)
            return VoiceTranslateResponse(
                target_language=req.target_language,
                localized_text=translated,
                provider="bhashini_api",
            )
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, IndexError, ValueError):
            pass

    prefix = {"hi": "[हिंदी सारांश]", "mr": "[मराठी सारांश]", "en": ""}[req.target_language]
    return VoiceTranslateResponse(
        target_language=req.target_language,
        localized_text=f"{prefix} {source_text}".strip(),
        provider="local_template",
    )


def synthesize_speech(req: VoiceSynthesizeRequest) -> VoiceSynthesizeResponse:
    """Synthesize speech WAV audio via Bhashini TTS with graceful browser fallback."""
    source_text = req.text.strip()
    if not source_text:
        raise ValueError("'text' must be non-empty.")

    api_key, valid_user_id = _get_bhashini_credentials()
    if api_key:
        try:
            audio_b64, spoken_text, service_id = _call_bhashini_tts(
                source_text,
                req.target_language,
                api_key,
                valid_user_id,
                gender=req.gender,
            )
            return VoiceSynthesizeResponse(
                target_language=req.target_language,
                spoken_text=spoken_text,
                audio_base64=audio_b64,
                mime_type="audio/wav",
                provider="bhashini_api",
                service_id=service_id,
            )
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, IndexError, ValueError):
            pass

    return VoiceSynthesizeResponse(
        target_language=req.target_language,
        spoken_text=source_text,
        audio_base64=None,
        mime_type="audio/wav",
        provider="browser_fallback",
        service_id=None,
    )


def _call_bhashini_asr(
    audio_base64: str,
    source_language: LanguageCode,
    audio_format: str,
    api_key: str,
    user_id: str | None = None,
) -> tuple[str, str]:
    """Run Bhashini ASR speech-to-text inference."""
    asr_service_id = _get_asr_service_id(source_language)
    data = _post_bhashini_pipeline(
        {
            "pipelineTasks": [
                {
                    "taskType": "asr",
                    "config": {
                        "language": {"sourceLanguage": source_language},
                        "serviceId": asr_service_id,
                        "audioFormat": audio_format,
                        "samplingRate": 16000,
                    },
                }
            ],
            "inputData": {"audio": [{"audioContent": audio_base64}]},
        },
        api_key=api_key,
        user_id=user_id,
    )
    outputs = data["pipelineResponse"][0].get("output") or []
    transcript = str(outputs[0].get("source") or "").strip() if outputs else ""
    if not transcript:
        raise ValueError("Bhashini ASR returned an empty transcript.")
    return transcript, asr_service_id


def transcribe_speech(req: VoiceTranscribeRequest) -> VoiceTranscribeResponse:
    """Transcribe spoken Hindi, Marathi, or English audio via Bhashini ASR with browser fallback."""
    audio_b64 = req.audio_base64.strip()
    if not audio_b64:
        raise ValueError("'audio_base64' must be non-empty.")

    api_key, valid_user_id = _get_bhashini_credentials()
    if api_key:
        try:
            transcript, service_id = _call_bhashini_asr(
                audio_b64,
                req.source_language,
                req.audio_format,
                api_key,
                valid_user_id,
            )
            return VoiceTranscribeResponse(
                source_language=req.source_language,
                transcript=transcript,
                provider="bhashini_api",
                service_id=service_id,
            )
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, IndexError, ValueError):
            pass

    return VoiceTranscribeResponse(
        source_language=req.source_language,
        transcript="",
        provider="browser_fallback",
        service_id=None,
    )
