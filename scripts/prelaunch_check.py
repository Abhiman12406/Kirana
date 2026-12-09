"""Pre-launch readiness and smoke-test script for KiranaPay Guard (RP-1)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from app.main import app

REQUIRED_DATA_FILES = (
    "data/supplier_master.json",
    "data/purchase_orders.json",
    "data/invoices_week1.json",
)

PRODUCTION_ENV_VARS = (
    "KIRANAPAY_API_KEY",
    "ALLOWED_CORS_ORIGINS",
    "OWNER_WHATSAPP_NUMBERS",
    "WHATSAPP_APP_SECRET",
    "WHATSAPP_VERIFY_TOKEN",
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
)


def _is_configured(name: str) -> bool:
    val = os.getenv(name, "").strip()
    return bool(val and "your-" not in val and "xxxx" not in val)


def run_prelaunch_check(*, production: bool = False) -> list[str]:
    """Run local data, env, and FastAPI smoke checks; return list of failure messages."""
    failures: list[str] = []

    for rel in REQUIRED_DATA_FILES:
        if not (ROOT_DIR / rel).is_file():
            failures.append(f"Missing required data file: {rel}")

    if production:
        if os.getenv("APP_ENV", "").strip().lower() != "production":
            failures.append("APP_ENV must be set to 'production' in production mode.")
        for var in PRODUCTION_ENV_VARS:
            if not _is_configured(var):
                failures.append(f"Missing or placeholder production env var: {var}")

    client = TestClient(app)
    health = client.get("/api/health")
    if health.status_code != 200:
        failures.append(f"/api/health returned {health.status_code} (expected 200).")
    elif health.headers.get("x-content-type-options") != "nosniff":
        failures.append("Missing X-Content-Type-Options: nosniff security header.")

    if production and _is_configured("KIRANAPAY_API_KEY"):
        unauth = client.get("/api/suppliers")
        if unauth.status_code != 401:
            failures.append(f"Expected 401 on unauthenticated /api/suppliers, got {unauth.status_code}.")

        api_key = os.environ["KIRANAPAY_API_KEY"].strip()
        sim = client.post(
            "/api/whatsapp/simulate",
            json={"text": "ping"},
            headers={"X-API-Key": api_key},
        )
        if sim.status_code != 403:
            failures.append(f"Expected 403 on /api/whatsapp/simulate in production, got {sim.status_code}.")

    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify KiranaPay Guard launch readiness.")
    parser.add_argument(
        "--production",
        action="store_true",
        help="Enforce strict production environment variable and fail-closed checks.",
    )
    args = parser.parse_args(argv)

    failures = run_prelaunch_check(production=args.production)
    if failures:
        for item in failures:
            print(f"[FAIL] {item}", file=sys.stderr)
        return 1

    mode = "production" if args.production else "development"
    print(f"[OK] Pre-launch readiness check passed ({mode} mode).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
