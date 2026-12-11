"""Security helpers: API authentication, CORS/env checks, upload magic-byte checks, CSV/SSRF guards."""

from __future__ import annotations

import hmac
import ipaddress
import os
import socket
from urllib.parse import urlparse

from fastapi import Header, HTTPException

_ALLOWED_WHATSAPP_MEDIA_HOSTS = (
    ".fbcdn.net",
    ".whatsapp.net",
    "lookaside.fbsbx.com",
    "graph.facebook.com",
)

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def is_production_env() -> bool:
    """Return True when APP_ENV is set to production."""
    return os.getenv("APP_ENV", "development").strip().lower() == "production"


def get_api_auth_key() -> str:
    """Return configured KIRANAPAY_API_KEY, ignoring placeholder values."""
    key = os.getenv("KIRANAPAY_API_KEY", "").strip()
    if not key or "your-" in key or "xxxx" in key:
        return ""
    return key


def require_api_auth(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    """Enforce API key auth when KIRANAPAY_API_KEY is set or APP_ENV=production."""
    expected = get_api_auth_key()
    if not expected:
        if is_production_env():
            raise HTTPException(
                status_code=503,
                detail="Server authentication is not configured.",
            )
        return

    provided = (x_api_key or "").strip()
    if not provided and authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer":
            provided = token.strip()

    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Unauthorized.")


def get_allowed_cors_origins() -> list[str]:
    """Return explicit CORS origins from ALLOWED_CORS_ORIGINS or local dev defaults."""
    raw = os.getenv("ALLOWED_CORS_ORIGINS", "").strip()
    if raw:
        return [
            normalized
            for origin in raw.split(",")
            if (normalized := origin.strip().rstrip("/"))
        ]
    return ["http://localhost:3000", "http://127.0.0.1:3000"]


def get_allowed_cors_origin_regex() -> str | None:
    """Return optional CORS origin regex from ALLOWED_CORS_ORIGIN_REGEX."""
    regex = os.getenv("ALLOWED_CORS_ORIGIN_REGEX", "").strip()
    return regex or None


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection characters in CSV cells."""
    text = "" if value is None else str(value)
    if text and text[0] in _CSV_FORMULA_PREFIXES:
        return f"'{text}"
    return text


def verify_upload_magic_bytes(
    file_bytes: bytes,
    *,
    ext: str,
    mime_type: str | None,
) -> bool:
    """Verify uploaded file content matches expected magic bytes for binary formats."""
    if not file_bytes:
        return False

    if ext == ".pdf" or mime_type == "application/pdf":
        return file_bytes.startswith(b"%PDF-")
    if ext == ".png" or mime_type == "image/png":
        return file_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg") or mime_type in ("image/jpeg", "image/jpg"):
        return file_bytes.startswith(b"\xff\xd8\xff")
    if ext == ".webp" or mime_type == "image/webp":
        return len(file_bytes) >= 12 and file_bytes[:4] == b"RIFF" and file_bytes[8:12] == b"WEBP"
    if ext in (".txt", ".json") or (mime_type and mime_type in ("text/plain", "text/csv", "application/json")):
        # Reject null bytes in text/json uploads
        return b"\x00" not in file_bytes[:4096]
    return False


def validate_whatsapp_media_url(url: str) -> None:
    """Validate that a Meta media download URL is HTTPS, on an allowlisted Meta host, and non-private."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Invalid media download URL scheme or host.")

    host = parsed.hostname.lower()
    host_allowed = any(
        host == allowed.lstrip(".") or host.endswith(allowed)
        for allowed in _ALLOWED_WHATSAPP_MEDIA_HOSTS
    )
    if not host_allowed:
        raise ValueError("Media download host is not an allowlisted Meta CDN domain.")

    try:
        addr_infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("Unable to resolve media download host.") from exc

    for info in addr_infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
        ):
            raise ValueError("Media download host resolved to a restricted IP address.")
