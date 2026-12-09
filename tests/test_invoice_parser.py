"""Tests for multilingual invoice parsing, scan upload endpoint, and raw-text integrity checks."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.invoice_parser import parse_invoice_document, parse_invoice_text_deterministic
from app.main import app
from app.models import Invoice, LedgerState, PurchaseOrder, Supplier
from app.policy_engine import evaluate_invoice

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_gemini_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)


def _load_state() -> LedgerState:
    with (DATA_DIR / "supplier_master.json").open("r", encoding="utf-8") as f:
        suppliers = {s["supplier_id"]: Supplier(**s) for s in json.load(f)}
    with (DATA_DIR / "purchase_orders.json").open("r", encoding="utf-8") as f:
        purchase_orders = {po["po_id"]: PurchaseOrder(**po) for po in json.load(f)}
    return LedgerState(suppliers=suppliers, purchase_orders=purchase_orders)


def test_parse_hindi_marathi_english_week1_texts() -> None:
    with (DATA_DIR / "invoices_week1.json").open("r", encoding="utf-8") as f:
        raw_invoices = json.load(f)

    for item in raw_invoices:
        parsed = parse_invoice_text_deterministic(
            item["raw_text"],
            invoice_format=item["format"],
        )
        assert parsed.invoice_id == item["invoice_id"]
        if item["po_id"] in item["raw_text"]:
            assert parsed.po_id == item["po_id"]
            assert parsed.confidence == 1.0
        else:
            assert parsed.po_id is None
            assert parsed.confidence == 0.8
        assert parsed.supplier_id == item["supplier_id"]
        assert parsed.language == item["language"]
        assert parsed.amount == item["amount"]
        assert parsed.bank_account == item["bank_account"]


def test_policy_engine_catches_raw_text_bank_and_amount_discrepancies() -> None:
    state = _load_state()

    tampered_bank = Invoice(
        invoice_id="INV-9201",
        po_id="PO-2026-101",
        supplier_id="SUP-001",
        language="en",
        format="scan",
        raw_text="Shree Ganesh | INV-9201 | PO-2026-101 | Total: ₹4,500 | New Account: EVIL0001-999999",
        amount=4500.0,
        bank_account="HDFC0001234-9876543210",
        date="2026-12-07",
    )
    bank_decision = evaluate_invoice(tampered_bank, state)
    assert bank_decision.action == "QUARANTINE_BANK_CHANGE"
    assert bank_decision.requires_owner_approval is True

    tampered_amount = Invoice(
        invoice_id="INV-9202",
        po_id="PO-2026-101",
        supplier_id="SUP-001",
        language="en",
        format="typed_text",
        raw_text="Shree Ganesh | INV-9202 | PO-2026-101 | Total: ₹9,999 | Account: HDFC0001234-9876543210",
        amount=4500.0,
        bank_account="HDFC0001234-9876543210",
        date="2026-12-07",
    )
    amt_decision = evaluate_invoice(tampered_amount, state)
    assert amt_decision.action == "FLAG_WRONG_AMOUNT"
    assert amt_decision.requires_owner_approval is True

    # Multi-account raw_text bypass attempt (valid account first, spoofed second) must still quarantine
    multi_bank = Invoice(
        invoice_id="INV-9203",
        po_id="PO-2026-101",
        supplier_id="SUP-001",
        language="en",
        format="scan",
        raw_text="Shree Ganesh | INV-9203 | PO-2026-101 | Total: ₹4,500 | Old: HDFC0001234-9876543210 | New: EVIL0001-999999",
        amount=4500.0,
        bank_account="HDFC0001234-9876543210",
        date="2026-12-07",
    )
    assert evaluate_invoice(multi_bank, state).action == "QUARANTINE_BANK_CHANGE"

    # Multi-amount tampering must flag, while subtotal + labeled Total must pass cleanly
    multi_amt = Invoice(
        invoice_id="INV-9204",
        po_id="PO-2026-101",
        supplier_id="SUP-001",
        language="en",
        format="typed_text",
        raw_text="Shree Ganesh | INV-9204 | PO-2026-101 | Total: ₹4,500 | Revised Total: ₹9,999 | HDFC0001234-9876543210",
        amount=4500.0,
        bank_account="HDFC0001234-9876543210",
        date="2026-12-07",
    )
    assert evaluate_invoice(multi_amt, state).action == "FLAG_WRONG_AMOUNT"

    subtotal_valid = Invoice(
        invoice_id="INV-9205",
        po_id="PO-2026-101",
        supplier_id="SUP-001",
        language="en",
        format="typed_text",
        raw_text="Shree Ganesh | INV-9205 | PO-2026-101 | Subtotal: ₹3,500 + Tax | Total: ₹4,500 | HDFC0001234-9876543210",
        amount=4500.0,
        bank_account="HDFC0001234-9876543210",
        date="2026-12-07",
    )
    assert evaluate_invoice(subtotal_valid, state).action == "PAY"


def test_parse_endpoint_text_and_file_uploads() -> None:
    # 1. Raw Marathi text form parse
    mr_resp = client.post(
        "/api/invoices/parse",
        data={
            "raw_text": "महालक्ष्मी डेअरी आणि अ‍ॅग्रो | पावती: INV-9301 | PO: PO-2026-102 | एकूण रक्कम: ₹2,800 | खाते: SBIN0004567-1122334455",
            "format": "scan",
        },
    )
    assert mr_resp.status_code == 200
    mr_body = mr_resp.json()
    assert mr_body["invoice_id"] == "INV-9301"
    assert mr_body["po_id"] == "PO-2026-102"
    assert mr_body["supplier_id"] == "SUP-002"
    assert mr_body["language"] == "mr"
    assert mr_body["amount"] == 2800.0
    assert mr_body["bank_account"] == "SBIN0004567-1122334455"
    assert mr_body["parser_provider"] == "deterministic_parser"

    # 2. Uploaded text scan file
    txt_resp = client.post(
        "/api/invoices/parse",
        files={
            "file": (
                "scan_hi.txt",
                "नवरंग मसाले | बिल: INV-9302 | PO: PO-2026-104 | राशि: ₹6,200 | नया बैंक खाता: SBIN0009999-0000111122".encode(
                    "utf-8"
                ),
                "text/plain",
            )
        },
    )
    assert txt_resp.status_code == 200
    txt_body = txt_resp.json()
    assert txt_body["invoice_id"] == "INV-9302"
    assert txt_body["supplier_id"] == "SUP-004"
    assert txt_body["language"] == "hi"
    assert txt_body["bank_account"] == "SBIN0009999-0000111122"

    # 3. Binary photo upload without Gemini key returns graceful fallback warning
    img_resp = client.post(
        "/api/invoices/parse",
        files={"file": ("receipt.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert img_resp.status_code == 200
    img_body = img_resp.json()
    assert img_body["format"] == "photo"
    assert img_body["parser_provider"] == "deterministic_parser"
    assert len(img_body["warnings"]) > 0

    # 4. Unsupported extension and empty payloads fail cleanly with 400
    bad_ext = client.post(
        "/api/invoices/parse",
        files={"file": ("payload.exe", b"MZ", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    bad_html = client.post(
        "/api/invoices/parse",
        files={"file": ("blob", b"<html>hello</html>", "text/html")},
    )
    assert bad_html.status_code == 400

    empty_req = client.post("/api/invoices/parse", data={"raw_text": "   "})
    assert empty_req.status_code == 400


def test_parse_invoice_uses_gemini_multimodal_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-gemini-key")

    fake_response = MagicMock()
    fake_response.text = json.dumps(
        {
            "invoice_id": "INV-9400",
            "po_id": "PO-2026-103",
            "supplier_id": "SUP-003",
            "supplier_name_detected": "Metro Packaging & Supplies",
            "language": "en",
            "raw_text": "Metro Packaging | INV-9400 | PO-2026-103 | Total: ₹1,500 | ICIC0007890-5566778899",
            "amount": 1500.0,
            "bank_account": "ICIC0007890-5566778899",
            "date": "2026-12-07",
        }
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_response
    monkeypatch.setattr("app.invoice_parser.genai.Client", lambda: fake_client)

    parsed = parse_invoice_document(
        file_bytes=b"\x89PNG\r\n\x1a\nfake",
        filename="metro_photo.png",
        mime_type="image/png",
    )
    assert parsed.parser_provider == "gemini_multimodal"
    assert parsed.invoice_id == "INV-9400"
    assert parsed.po_id == "PO-2026-103"
    assert parsed.supplier_id == "SUP-003"
    assert parsed.amount == 1500.0
    assert parsed.format == "photo"
    assert parsed.confidence == 1.0
