"""Security and hardening tests for auth, headers, WhatsApp guards, uploads, CSV, and SSRF."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.main import app
from app.security import (
    get_allowed_cors_origin_regex,
    get_allowed_cors_origins,
    sanitize_csv_cell,
    validate_whatsapp_media_url,
)
from app.whatsapp import whatsapp_service
from app.workflow_runner import workflow_service

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean_security_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("KIRANAPAY_API_KEY", raising=False)
    monkeypatch.delenv("OWNER_WHATSAPP_NUMBERS", raising=False)
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.delenv("WHATSAPP_VERIFY_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)
    whatsapp_service.clear_outbox()


def test_security_headers_present(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["content-security-policy"] == "default-src 'self'"
    assert "strict-transport-security" not in resp.headers

    monkeypatch.setenv("APP_ENV", "production")
    prod_resp = client.get("/api/health")
    assert prod_resp.status_code == 200
    assert "strict-transport-security" in prod_resp.headers


def test_api_key_auth_and_production_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KIRANAPAY_API_KEY", "test-api-key-123")
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/suppliers").status_code == 401
    assert client.get("/api/suppliers", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/suppliers", headers={"X-API-Key": "test-api-key-123"}).status_code == 200
    assert (
        client.get("/api/suppliers", headers={"Authorization": "Bearer test-api-key-123"}).status_code
        == 200
    )

    monkeypatch.delenv("KIRANAPAY_API_KEY", raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    assert client.get("/api/suppliers").status_code == 503


def test_whatsapp_webhook_fails_closed_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")

    verify_resp = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "kiranapay-verify-token",
            "hub.challenge": "123",
        },
    )
    assert verify_resp.status_code == 403

    payload = json.dumps({"object": "whatsapp_business_account", "entry": []}).encode("utf-8")
    post_resp = client.post(
        "/api/whatsapp/webhook",
        content=payload,
        headers={"Content-Type": "application/json"},
    )
    assert post_resp.status_code == 403

    monkeypatch.setenv("KIRANAPAY_API_KEY", "prod-test-key")
    sim_resp = client.post(
        "/api/whatsapp/simulate",
        json={"text": "hello"},
        headers={"X-API-Key": "prod-test-key"},
    )
    assert sim_resp.status_code == 403


def test_whatsapp_owner_allowlist_blocks_unauthorized_approval(monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.post("/api/run-week").status_code == 200
    monkeypatch.setenv("OWNER_WHATSAPP_NUMBERS", "+919820011111")

    attacker_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919999900000",
            "button_id": "APPROVE:INV-9004",
            "button_title": "Approve",
        },
    )
    assert attacker_resp.status_code == 200
    assert attacker_resp.json()["events"][0]["type"] == "unauthorized_decision_attempt"

    owner_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820011111",
            "button_id": "REJECT:INV-9004",
            "button_title": "Reject",
        },
    )
    assert owner_resp.status_code == 200
    assert owner_resp.json()["events"][0]["type"] == "owner_decision"
    assert owner_resp.json()["events"][0]["status"] == "rejected"


def test_upload_magic_bytes_validation() -> None:
    bad_png = client.post(
        "/api/invoices/parse",
        files={"file": ("evil.png", b"<script>alert(1)</script>", "image/png")},
    )
    assert bad_png.status_code == 400

    valid_png = client.post(
        "/api/invoices/parse",
        files={"file": ("bill.png", b"\x89PNG\r\n\x1a\nfakepngbody", "image/png")},
    )
    assert valid_png.status_code == 200


def test_csv_formula_neutralization() -> None:
    assert sanitize_csv_cell("=CMD('calc')") == "'=CMD('calc')"
    assert sanitize_csv_cell("+1+1") == "'+1+1"
    assert sanitize_csv_cell("-100") == "'-100"
    assert sanitize_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_csv_cell("INV-9001") == "INV-9001"


def test_ssrf_media_url_validation() -> None:
    with pytest.raises(ValueError):
        validate_whatsapp_media_url("http://lookaside.fbsbx.com/media/1")
    with pytest.raises(ValueError):
        validate_whatsapp_media_url("https://169.254.169.254/latest/meta-data/")
    with pytest.raises(ValueError):
        validate_whatsapp_media_url("https://localhost/internal")


def test_rate_limit_guard_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main_mod, "_RATE_LIMIT_MAX_REQUESTS", 3)
    main_mod._RATE_LIMIT_BUCKETS.clear()

    for _ in range(3):
        assert client.post("/api/voice/translate", json={"target_language": "en", "text": "ok"}).status_code == 200

    blocked = client.post("/api/voice/translate", json={"target_language": "en", "text": "ok"})
    assert blocked.status_code == 429
    main_mod._RATE_LIMIT_BUCKETS.clear()


def test_run_chat_prefixes_json_brace_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-routing-check")
    captured_texts: list[str] = []

    async def _fake_run_async(*, user_id: str, session_id: str, new_message):
        del user_id, session_id
        captured_texts.append(new_message.parts[0].text)
        if False:
            yield None

    with patch.object(workflow_service.runner, "run_async", side_effect=_fake_run_async):
        outcome = asyncio.run(
            workflow_service.run_chat(
                message='{"invoice": {"invoice_id": "INV-1"}}',
                session_id="sec-chat-check",
            )
        )

    assert captured_texts == ['Chat query: {"invoice": {"invoice_id": "INV-1"}}']
    assert outcome.provider == "deterministic_tool_router"


def test_list_endpoints_pagination() -> None:
    assert client.post("/api/run-week").status_code == 200
    inv_page = client.get("/api/invoices", params={"limit": 2, "offset": 1})
    assert inv_page.status_code == 200
    assert len(inv_page.json()) == 2
    assert inv_page.json()[0]["record_id"] == 2

    logs_page = client.get("/api/logs", params={"limit": 3, "offset": 2})
    assert logs_page.status_code == 200
    assert len(logs_page.json()) == 3
    assert logs_page.json()[0]["id"] == 3

    bad_limit = client.get("/api/invoices", params={"limit": 1000})
    assert bad_limit.status_code == 422


def test_root_endpoint_and_cors_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.json()["status"] == "ok"
    assert root_resp.json()["health"] == "/api/health"

    monkeypatch.setenv(
        "ALLOWED_CORS_ORIGINS",
        " https://app.vercel.app/ , http://localhost:3000/ ",
    )
    assert get_allowed_cors_origins() == [
        "https://app.vercel.app",
        "http://localhost:3000",
    ]

    monkeypatch.delenv("ALLOWED_CORS_ORIGIN_REGEX", raising=False)
    assert get_allowed_cors_origin_regex() is None
    monkeypatch.setenv("ALLOWED_CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app")
    assert get_allowed_cors_origin_regex() == r"https://.*\.vercel\.app"
