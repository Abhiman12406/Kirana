"""WhatsApp Business Cloud API HTTP client, signature verification, and payload builders."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import urllib.error
import urllib.request
import uuid
from typing import Any

from app.db import ProcessedInvoiceRecord
from app.security import is_production_env, validate_whatsapp_media_url

DEFAULT_VERIFY_TOKEN = "kiranapay-verify-token"
DEFAULT_GRAPH_VERSION = "v21.0"
MAX_WHATSAPP_MEDIA_BYTES = 5 * 1024 * 1024
_MEDIA_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def get_whatsapp_access_token() -> str:
    token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    if not token or "your-" in token or "xxxx" in token:
        return ""
    return token


def get_whatsapp_phone_number_id() -> str:
    phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not phone_id or "your-" in phone_id or "xxxx" in phone_id:
        return ""
    return phone_id


def is_whatsapp_configured() -> bool:
    """Return True when both Meta WhatsApp access token and phone number ID are configured."""
    return bool(get_whatsapp_access_token() and get_whatsapp_phone_number_id())


def get_whatsapp_verify_token() -> str:
    token = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
    if token:
        return token
    if is_production_env() or is_whatsapp_configured():
        return ""
    return DEFAULT_VERIFY_TOKEN


def get_whatsapp_app_secret() -> str:
    secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    if not secret or "your-" in secret or "xxxx" in secret:
        return ""
    return secret


def get_owner_whatsapp_numbers() -> set[str]:
    """Return normalized allowlisted shop-owner WhatsApp numbers from OWNER_WHATSAPP_NUMBERS."""
    raw = os.getenv("OWNER_WHATSAPP_NUMBERS", "").strip()
    if not raw:
        return set()
    return {re.sub(r"[^\d+]", "", item.strip()) for item in raw.split(",") if item.strip()}


def is_authorized_owner_sender(sender: str) -> bool:
    """Enforce owner allowlist when OWNER_WHATSAPP_NUMBERS is configured or in production."""
    allowlist = get_owner_whatsapp_numbers()
    if not allowlist:
        return not is_production_env()
    normalized_sender = re.sub(r"[^\d+]", "", sender.strip())
    normalized_digits = normalized_sender.lstrip("+")
    for allowed in allowlist:
        if normalized_sender == allowed or normalized_digits == allowed.lstrip("+"):
            return True
    return False


def get_whatsapp_graph_version() -> str:
    return os.getenv("WHATSAPP_GRAPH_API_VERSION", "").strip() or DEFAULT_GRAPH_VERSION


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Validate X-Hub-Signature-256. Fails closed in production or when WhatsApp Cloud API is configured."""
    secret = get_whatsapp_app_secret()
    if not secret:
        return not (is_production_env() or is_whatsapp_configured())
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    provided_hex = signature_header.split("=", 1)[1].strip()
    expected_hex = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_hex, provided_hex)


def graph_post_json(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    token = get_whatsapp_access_token()
    version = get_whatsapp_graph_version()
    url = f"https://graph.facebook.com/{version}/{path.lstrip('/')}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def graph_upload_media(media_bytes: bytes, mime_type: str, filename: str) -> str | None:
    token = get_whatsapp_access_token()
    phone_id = get_whatsapp_phone_number_id()
    version = get_whatsapp_graph_version()
    if not token or not phone_id:
        return None

    boundary = f"----KiranaPayBoundary{uuid.uuid4().hex[:12]}"
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="messaging_product"\r\n\r\n'
        f"whatsapp\r\n".encode("utf-8"),
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="type"\r\n\r\n'
        f"{mime_type}\r\n".encode("utf-8"),
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"),
        media_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    url = f"https://graph.facebook.com/{version}/{phone_id}/media"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data.get("id")


def decode_base64_bounded(b64_data: str) -> bytes:
    try:
        raw = base64.b64decode(b64_data, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid base64 media payload.") from exc
    if len(raw) > MAX_WHATSAPP_MEDIA_BYTES:
        raise ValueError("Media payload exceeds the 5 MB limit.")
    return raw


def graph_download_media(media_id: str) -> tuple[bytes, str | None]:
    if not _MEDIA_ID_RE.fullmatch(media_id):
        raise ValueError(f"Invalid WhatsApp media ID: {media_id!r}")

    token = get_whatsapp_access_token()
    version = get_whatsapp_graph_version()
    meta_url = f"https://graph.facebook.com/{version}/{media_id}"
    meta_req = urllib.request.Request(
        meta_url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(meta_req, timeout=15) as resp:
        meta = json.loads(resp.read().decode("utf-8"))

    download_url = meta.get("url")
    mime_type = meta.get("mime_type")
    if not download_url or not isinstance(download_url, str):
        raise ValueError(f"WhatsApp media {media_id} did not return a valid download URL.")
    validate_whatsapp_media_url(download_url)

    file_req = urllib.request.Request(
        download_url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(file_req, timeout=20) as file_resp:
        data = file_resp.read(MAX_WHATSAPP_MEDIA_BYTES + 1)
    if len(data) > MAX_WHATSAPP_MEDIA_BYTES:
        raise ValueError("Downloaded WhatsApp media exceeds the 5 MB limit.")
    return data, mime_type


def build_interactive_prepay_payload(
    to: str,
    record: ProcessedInvoiceRecord,
    localized_text: str,
) -> dict[str, Any]:
    """Build a Meta WhatsApp Cloud API interactive 2-button Pre-Pay Verification Card."""
    inv = record.invoice
    header_text = "KiranaPay Guard [TEST MODE]"[:60]
    body_text = (
        f"{localized_text}\n\n"
        f"Invoice: {inv.invoice_id} | ₹{inv.amount:,.2f}\n"
        f"Reason: {record.decision.reason}"
    )[:1024]
    footer_text = "Tap a button or reply with a voice note"[:60]
    pay_title = f"Pay ₹{int(round(inv.amount))}"[:20]
    reject_title = "Reject / Hold"[:20]

    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "interactive",
        "interactive": {
            "type": "button",
            "header": {"type": "text", "text": header_text},
            "body": {"text": body_text},
            "footer": {"text": footer_text},
            "action": {
                "buttons": [
                    {
                        "type": "reply",
                        "reply": {
                            "id": f"APPROVE:{inv.invoice_id}",
                            "title": pay_title,
                        },
                    },
                    {
                        "type": "reply",
                        "reply": {
                            "id": f"REJECT:{inv.invoice_id}",
                            "title": reject_title,
                        },
                    },
                ]
            },
        },
    }


def build_text_payload(to: str, body_text: str) -> dict[str, Any]:
    """Build a Meta WhatsApp Cloud API plain text message payload."""
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "text",
        "text": {"preview_url": False, "body": body_text[:4096]},
    }
