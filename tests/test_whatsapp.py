"""Tests for WhatsApp Business Cloud API integration and local simulator."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.whatsapp import whatsapp_service

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean_whatsapp_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep WhatsApp tests deterministic and offline by default."""
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.delenv("WHATSAPP_VERIFY_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    whatsapp_service.clear_outbox()


def test_whatsapp_status_and_webhook_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    status_resp = client.get("/api/whatsapp/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["mode"] == "local_simulator"
    assert status_resp.json()["configured"] is False

    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "my-secret-verify")
    ok_resp = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "my-secret-verify",
            "hub.challenge": "challenge-12345",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.text == "challenge-12345"

    bad_resp = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong-token",
            "hub.challenge": "challenge-12345",
        },
    )
    assert bad_resp.status_code == 403


def test_whatsapp_webhook_hmac_signature_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "super-secret-app-key")
    payload = {"object": "whatsapp_business_account", "entry": []}
    raw = json.dumps(payload).encode("utf-8")

    bad = client.post(
        "/api/whatsapp/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert bad.status_code == 403

    sig = hmac.new(b"super-secret-app-key", raw, hashlib.sha256).hexdigest()
    good = client.post(
        "/api/whatsapp/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": f"sha256={sig}"},
    )
    assert good.status_code == 200
    assert good.json()["processed_messages"] == 0


def test_whatsapp_closed_loop_invoice_card_and_button_approval() -> None:
    # Reset ledger via run-week so POs and suppliers are clean
    run_resp = client.post("/api/run-week")
    assert run_resp.status_code == 200

    # Submit a flagged wrong-amount invoice via WhatsApp text
    sim_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820011111",
            "text": "Shree Ganesh Kirana INV-9901 PO-2026-101 Total ₹5200 HDFCBANK-11223344",
        },
    )
    assert sim_resp.status_code == 200
    body = sim_resp.json()
    assert body["processed_messages"] == 1
    assert body["events"][0]["type"] == "invoice_evaluated"
    assert body["events"][0]["action"] == "FLAG_WRONG_AMOUNT"
    assert body["events"][0]["status"] == "pending_approval"

    # Expect voice note + interactive 2-button Pre-Pay Verification Card
    msg_types = [m["message_type"] for m in body["outbound_messages"]]
    assert msg_types == ["audio", "interactive"]
    card = body["outbound_messages"][1]["payload"]["interactive"]
    buttons = card["action"]["buttons"]
    assert len(buttons) == 2
    assert buttons[0]["reply"]["id"] == "APPROVE:INV-9901"
    assert buttons[1]["reply"]["id"] == "REJECT:INV-9901"
    assert len(buttons[0]["reply"]["title"]) <= 20

    # Tap Approve button on WhatsApp
    approve_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820011111",
            "button_id": "APPROVE:INV-9901",
            "button_title": "Pay ₹5200",
        },
    )
    assert approve_resp.status_code == 200
    approve_body = approve_resp.json()
    assert approve_body["events"][0]["type"] == "owner_decision"
    assert approve_body["events"][0]["approved"] is True
    assert approve_body["events"][0]["status"] == "approved"
    assert "[TEST MODE]" in approve_body["outbound_messages"][0]["payload"]["text"]["body"]


def test_whatsapp_voice_note_rejection_and_photo_duplicate() -> None:
    run_resp = client.post("/api/run-week")
    assert run_resp.status_code == 200

    # Reject pending quarantined bank-change invoice INV-9004 via Hindi voice note
    voice_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820022222",
            "mock_transcript": "INV-9004 को रोको",
        },
    )
    assert voice_resp.status_code == 200
    voice_body = voice_resp.json()
    assert voice_body["events"][0]["type"] == "owner_decision"
    assert voice_body["events"][0]["invoice_id"] == "INV-9004"
    assert voice_body["events"][0]["approved"] is False
    assert voice_body["events"][0]["status"] == "rejected"

    # Send a photo bill twice -> second upload blocked as duplicate by content_hash
    fake_jpg = base64.b64encode(b"\xff\xd8\xff\xe0fake-kirana-bill-bytes").decode("ascii")
    first_photo = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820022222",
            "image_base64": fake_jpg,
            "caption": "Metro Packaging INV-9950 PO-2026-103 ₹1500 ICIC0007890-5566778899",
        },
    )
    assert first_photo.status_code == 200
    assert first_photo.json()["events"][0]["action"] == "PAY"

    dup_photo = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820022222",
            "image_base64": fake_jpg,
            "caption": "Metro Packaging INV-9951 PO-2026-103 ₹1500 ICIC0007890-5566778899",
        },
    )
    assert dup_photo.status_code == 200
    assert dup_photo.json()["events"][0]["action"] == "BLOCK_DUPLICATE"


def test_whatsapp_chat_fallback_and_live_graph_api(monkeypatch: pytest.MonkeyPatch) -> None:
    chat_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820033333",
            "text": "What is my remaining weekly budget?",
        },
    )
    assert chat_resp.status_code == 200
    assert chat_resp.json()["events"][0]["type"] == "assistant_chat"
    assert chat_resp.json()["outbound_messages"][0]["message_type"] == "text"

    # Verify live Graph API dispatch path when credentials are set
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "live-test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    calls: list[tuple[str, dict]] = []

    def _fake_graph_post(path: str, payload: dict) -> dict:
        calls.append((path, payload))
        return {"messages": [{"id": "wamid.live.999"}]}

    monkeypatch.setattr("app.whatsapp._graph_post_json", _fake_graph_post)

    live_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820033333",
            "text": "How much cash balance is left?",
        },
    )
    assert live_resp.status_code == 200
    body = live_resp.json()
    assert body["mode"] == "whatsapp_cloud_api"
    assert len(calls) == 1
    assert calls[0][0] == "1234567890/messages"
    assert body["outbound_messages"][0]["provider"] == "whatsapp_cloud_api"
    assert body["outbound_messages"][0]["graph_message_id"] == "wamid.live.999"

    outbox_resp = client.get("/api/whatsapp/outbox")
    assert outbox_resp.status_code == 200
    assert len(outbox_resp.json()) >= 2

    clear_resp = client.delete("/api/whatsapp/outbox")
    assert clear_resp.status_code == 200
    assert client.get("/api/whatsapp/outbox").json() == []


def test_whatsapp_partial_credentials_and_media_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.whatsapp import _graph_download_media

    # Partial credentials must stay in local_simulator mode
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "only-token-no-phone")
    monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)
    status_one = client.get("/api/whatsapp/status").json()
    assert status_one["configured"] is False
    assert status_one["mode"] == "local_simulator"

    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    status_two = client.get("/api/whatsapp/status").json()
    assert status_two["configured"] is False
    assert status_two["mode"] == "local_simulator"

    # Invalid base64 in simulate returns structured media_error instead of 500
    bad_b64_resp = client.post(
        "/api/whatsapp/simulate",
        json={
            "from_number": "+919820044444",
            "image_base64": "!!!not-valid-base64!!!",
            "caption": "INV-9999",
        },
    )
    assert bad_b64_resp.status_code == 200
    assert bad_b64_resp.json()["events"][0]["type"] == "media_error"

    # Path traversal media_id is rejected before any Graph API call
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "live-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    with pytest.raises(ValueError, match="Invalid WhatsApp media ID"):
        _graph_download_media("../../evil")
