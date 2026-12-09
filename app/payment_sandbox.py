"""Stripe Test Mode payment executor with deterministic local mock UPI fallback."""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Literal

from pydantic import BaseModel, Field

PaymentMode = Literal["stripe_test", "mock_upi"]
PaymentStatus = Literal["captured", "processed", "failed"]

# Only Stripe Test Mode PaymentIntents endpoint is used; live keys are rejected.
STRIPE_TEST_API_BASE = "https://api.stripe.com/v1"


class PaymentReceipt(BaseModel):
    """Structured receipt returned by the payment sandbox executor."""

    invoice_id: str
    supplier_id: str
    amount: float = Field(gt=0)
    currency: str = "INR"
    transaction_id: str
    mode: PaymentMode
    status: PaymentStatus
    upi_id: str | None = None
    message: str


def _is_test_key(secret_key: str) -> bool:
    """Ensure only Stripe test keys (`sk_test_...` or `rk_test_...`) are accepted."""
    return (
        (secret_key.startswith("sk_test_") or secret_key.startswith("rk_test_"))
        and "xxxx" not in secret_key
        and "your-" not in secret_key
    )


def _mock_transaction_id(invoice_id: str, supplier_id: str, amount: float) -> str:
    digest = hashlib.sha256(f"{invoice_id}:{supplier_id}:{amount:.2f}".encode("utf-8")).hexdigest()[:12]
    return f"pay_mock_{digest}"


def _execute_stripe_test_payment(
    *,
    secret_key: str,
    invoice_id: str,
    supplier_id: str,
    amount: float,
    upi_id: str | None,
) -> PaymentReceipt:
    """Create and confirm a Stripe Test Mode PaymentIntent (in paise)."""
    amount_paise = int(round(amount * 100))
    payload = urllib.parse.urlencode(
        {
            "amount": str(amount_paise),
            "currency": "inr",
            "payment_method": "pm_card_visa",
            "confirm": "true",
            "automatic_payment_methods[enabled]": "true",
            "automatic_payment_methods[allow_redirects]": "never",
            "description": f"KiranaPay Guard payout for {invoice_id} ({supplier_id})",
            "metadata[invoice_id]": invoice_id,
            "metadata[supplier_id]": supplier_id,
            "metadata[upi_id]": upi_id or "",
            "metadata[environment]": "test_mode",
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url=f"{STRIPE_TEST_API_BASE}/payment_intents",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )

    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    intent_id = str(data.get("id") or _mock_transaction_id(invoice_id, supplier_id, amount))
    return PaymentReceipt(
        invoice_id=invoice_id,
        supplier_id=supplier_id,
        amount=amount,
        transaction_id=intent_id,
        mode="stripe_test",
        status="processed",
        upi_id=upi_id,
        message=f"Executed Stripe Test Mode PaymentIntent {intent_id} for ₹{amount:,.2f}.",
    )


def execute_test_payment(
    *,
    invoice_id: str,
    supplier_id: str,
    amount: float,
    upi_id: str | None = None,
) -> PaymentReceipt:
    """Execute a payout in Stripe Test Mode, falling back to local mock UPI.

    Never calls live payment endpoints: non-test Stripe keys (`sk_live_...`, `rk_live_...`)
    are rejected and safely fall back to `mock_upi`.
    """
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero.")

    secret_key = os.getenv("STRIPE_SECRET_KEY", "").strip()

    if secret_key and _is_test_key(secret_key):
        try:
            return _execute_stripe_test_payment(
                secret_key=secret_key,
                invoice_id=invoice_id,
                supplier_id=supplier_id,
                amount=amount,
                upi_id=upi_id,
            )
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
            # Graceful fallback if sandbox is unreachable or rate-limited during demo
            pass

    tx_id = _mock_transaction_id(invoice_id, supplier_id, amount)
    return PaymentReceipt(
        invoice_id=invoice_id,
        supplier_id=supplier_id,
        amount=amount,
        transaction_id=tx_id,
        mode="mock_upi",
        status="processed",
        upi_id=upi_id,
        message=f"Executed local Mock UPI test payment {tx_id} for ₹{amount:,.2f}.",
    )
