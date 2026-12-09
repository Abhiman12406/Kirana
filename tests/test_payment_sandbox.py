"""Unit tests for the Stripe Test Mode executor and local mock UPI fallback."""

from __future__ import annotations

import io
import json
from unittest.mock import patch

import pytest

from app.payment_sandbox import PaymentReceipt, execute_test_payment


def test_mock_fallback_when_keys_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)

    receipt = execute_test_payment(
        invoice_id="INV-9001",
        supplier_id="SUP-001",
        amount=4500.0,
        upi_id="ganesh@upi",
    )

    assert isinstance(receipt, PaymentReceipt)
    assert receipt.mode == "mock_upi"
    assert receipt.status == "processed"
    assert receipt.transaction_id.startswith("pay_mock_")
    assert receipt.amount == 4500.0


def test_live_keys_are_never_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_should_never_run")

    with patch("urllib.request.urlopen") as mock_urlopen:
        receipt = execute_test_payment(
            invoice_id="INV-9002",
            supplier_id="SUP-002",
            amount=2800.0,
        )

    mock_urlopen.assert_not_called()
    assert receipt.mode == "mock_upi"
    assert receipt.transaction_id.startswith("pay_mock_")


def test_stripe_test_mode_used_with_valid_test_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_abc123456")

    fake_response = io.BytesIO(json.dumps({"id": "pi_test_999", "status": "succeeded"}).encode("utf-8"))

    class _FakeResp:
        def __enter__(self):
            return fake_response

        def __exit__(self, exc_type, exc, tb):
            return False

    with patch("urllib.request.urlopen", return_value=_FakeResp()) as mock_urlopen:
        receipt = execute_test_payment(
            invoice_id="INV-9001",
            supplier_id="SUP-001",
            amount=4500.0,
            upi_id="ganesh@upi",
        )

    mock_urlopen.assert_called_once()
    assert receipt.mode == "stripe_test"
    assert receipt.transaction_id == "pi_test_999"
    assert receipt.status == "processed"


def test_invalid_amount_raises_value_error() -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        execute_test_payment(invoice_id="INV-000", supplier_id="SUP-001", amount=0)
