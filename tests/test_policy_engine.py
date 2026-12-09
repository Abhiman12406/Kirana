"""Unit tests for the 4-Gate Policy Engine."""

from __future__ import annotations

import json
from pathlib import Path

from app.models import Invoice, LedgerState, PurchaseOrder, Supplier
from app.policy_engine import (
    clear_pending_invoice,
    compute_composite_key,
    compute_content_hash,
    evaluate_batch,
    evaluate_invoice,
    record_paid_invoice,
    record_pending_invoice,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _make_base_state() -> LedgerState:
    suppliers = {
        "SUP-001": Supplier(
            supplier_id="SUP-001",
            name="Shree Ganesh Kirana Wholesale",
            language="hi",
            bank_account="HDFC0001234-9876543210",
            upi_id="ganeshwholesale@okhdfcbank",
            status="verified",
        )
    }
    purchase_orders = {
        "PO-2026-101": PurchaseOrder(
            po_id="PO-2026-101",
            supplier_id="SUP-001",
            expected_amount=4500.0,
            items=["Toor Dal 50kg"],
            date="2026-12-01",
        )
    }
    return LedgerState(
        suppliers=suppliers,
        purchase_orders=purchase_orders,
        weekly_budget_cap=15000.0,
        spent_this_week=0.0,
        cash_balance=20000.0,
        cash_safety_threshold=5000.0,
    )


def _make_invoice(**overrides: object) -> Invoice:
    base = {
        "invoice_id": "INV-9001",
        "po_id": "PO-2026-101",
        "supplier_id": "SUP-001",
        "language": "hi",
        "format": "typed_text",
        "raw_text": "Test invoice",
        "amount": 4500.0,
        "bank_account": "HDFC0001234-9876543210",
        "date": "2026-12-01",
    }
    base.update(overrides)
    return Invoice(**base)  # type: ignore[arg-type]


def test_pay_valid_invoice() -> None:
    state = _make_base_state()
    decision = evaluate_invoice(_make_invoice(), state)

    assert decision.action == "PAY"
    assert decision.requires_owner_approval is False
    assert decision.cash_flow_warning is False
    assert decision.remaining_budget == 10500.0
    assert decision.projected_cash_balance == 15500.0


def test_block_duplicate_invoice() -> None:
    state = _make_base_state()
    state.paid_invoice_ids.add("INV-9001")

    decision = evaluate_invoice(_make_invoice(), state)

    assert decision.action == "BLOCK_DUPLICATE"
    assert decision.requires_owner_approval is False


def test_flag_wrong_amount_and_missing_po() -> None:
    state = _make_base_state()

    wrong_amt = evaluate_invoice(_make_invoice(amount=5200.0), state)
    assert wrong_amt.action == "FLAG_WRONG_AMOUNT"
    assert wrong_amt.requires_owner_approval is True
    assert wrong_amt.matched_po_amount == 4500.0

    missing_po = evaluate_invoice(_make_invoice(po_id="PO-UNKNOWN"), state)
    assert missing_po.action == "FLAG_WRONG_AMOUNT"
    assert missing_po.requires_owner_approval is True


def test_quarantine_bank_change_keeps_master_read_only() -> None:
    state = _make_base_state()
    original_bank = state.suppliers["SUP-001"].bank_account

    decision = evaluate_invoice(
        _make_invoice(bank_account="SBIN0009999-0000111122"),
        state,
    )

    assert decision.action == "QUARANTINE_BANK_CHANGE"
    assert decision.requires_owner_approval is True
    assert state.suppliers["SUP-001"].bank_account == original_bank


def test_hold_budget_limit() -> None:
    state = _make_base_state()
    state.spent_this_week = 12000.0

    decision = evaluate_invoice(_make_invoice(amount=4500.0), state)

    assert decision.action == "HOLD_BUDGET_LIMIT"
    assert decision.requires_owner_approval is True


def test_cash_flow_warning_triggered_below_safety_threshold() -> None:
    state = _make_base_state()
    state.cash_balance = 8000.0
    state.cash_safety_threshold = 5000.0

    decision = evaluate_invoice(_make_invoice(amount=4500.0), state)

    assert decision.action == "PAY"
    assert decision.cash_flow_warning is True
    assert decision.cash_flow_warning_message is not None
    assert decision.projected_cash_balance == 3500.0


def test_week1_synthetic_dataset_matches_expected_outcomes() -> None:
    with (DATA_DIR / "supplier_master.json").open("r", encoding="utf-8") as f:
        suppliers = {s["supplier_id"]: Supplier(**s) for s in json.load(f)}
    with (DATA_DIR / "purchase_orders.json").open("r", encoding="utf-8") as f:
        purchase_orders = {po["po_id"]: PurchaseOrder(**po) for po in json.load(f)}
    with (DATA_DIR / "invoices_week1.json").open("r", encoding="utf-8") as f:
        invoices = [Invoice(**inv) for inv in json.load(f)]

    initial_state = LedgerState(
        suppliers=suppliers,
        purchase_orders=purchase_orders,
        weekly_budget_cap=15000.0,
        spent_this_week=0.0,
        cash_balance=20000.0,
        cash_safety_threshold=5000.0,
    )

    decisions, final_state = evaluate_batch(invoices, initial_state)

    assert len(decisions) == 6
    for inv, dec in zip(invoices, decisions):
        assert dec.action == inv.expected_outcome, (
            f"Mismatch for {inv.invoice_id}: got {dec.action}, expected {inv.expected_outcome}"
        )

    assert final_state.spent_this_week == 7300.0
    assert final_state.paid_invoice_ids == {"INV-9001", "INV-9002"}
    assert final_state.suppliers["SUP-004"].bank_account == "AXIS0002345-4433221100"


def test_block_duplicate_when_invoice_is_pending_and_hold_on_cash_floor() -> None:
    pending_state = _make_base_state()
    pending_state.pending_invoice_ids.add("INV-9001")
    dup_pending = evaluate_invoice(_make_invoice(), pending_state)
    assert dup_pending.action == "BLOCK_DUPLICATE"
    assert "queued for owner approval" in dup_pending.reason

    floor_state = _make_base_state()
    floor_state.cash_balance = 8000.0
    floor_state.cash_safety_threshold = 5000.0
    floor_state.hold_on_cash_floor = True
    held = evaluate_invoice(_make_invoice(amount=4500.0), floor_state)
    assert held.action == "HOLD_BUDGET_LIMIT"
    assert held.requires_owner_approval is True
    assert held.cash_flow_warning is True
    assert held.cash_flow_warning_message is not None


def test_block_duplicate_via_composite_key_with_different_invoice_id() -> None:
    state = _make_base_state()
    original = _make_invoice(
        invoice_id="INV-9001",
        raw_text="Shree Ganesh | Bill: INV-9001 | PO: PO-2026-101 | Total: ₹4,500",
    )
    resubmitted_different_text = _make_invoice(
        invoice_id="INV-9001-COPY",
        supplier_id=" sup-001 ",
        po_id="po-2026-101",
        amount=4500.0,
        date="2026-12-01",
        raw_text="Re-typed photo of Ganesh Kirana bill ₹4,500 on same date",
    )

    decisions, final_state = evaluate_batch([original, resubmitted_different_text], state)

    assert [d.action for d in decisions] == ["PAY", "BLOCK_DUPLICATE"]
    assert decisions[1].requires_owner_approval is False
    assert "composite match" in decisions[1].reason.lower()
    assert compute_composite_key(original) in final_state.paid_composite_keys
    assert final_state.spent_this_week == 4500.0


def test_block_duplicate_via_raw_text_and_uploaded_content_hash() -> None:
    state = _make_base_state()
    original_text = (
        "श्री गणेश किराना होलसेल | बिल नं: INV-9001 | PO: PO-2026-101 | "
        "कुल राशि: ₹4,500 | खाता: HDFC0001234-9876543210"
    )
    original = _make_invoice(
        invoice_id="INV-9001",
        date="2026-12-01",
        raw_text=original_text,
        content_hash="sha256-photo-bytes-001",
    )
    record_paid_invoice(state, original)

    # Forwarded 3 days later with a different invoice_id & extra whitespace/newlines
    reformatted_copy = _make_invoice(
        invoice_id="INV-9001-COPY",
        date="2026-12-04",
        raw_text=f"  {original_text.replace(' | ', '  |\n ')}  ",
    )
    dup_by_text = evaluate_invoice(reformatted_copy, state)
    assert dup_by_text.action == "BLOCK_DUPLICATE"
    assert dup_by_text.requires_owner_approval is False
    assert "content hash" in dup_by_text.reason.lower()
    expected_hash = compute_content_hash(original)
    assert expected_hash is not None
    assert expected_hash[:12] in dup_by_text.reason

    # Re-uploaded same binary image hash even with different OCR text and date
    reuploaded_photo = _make_invoice(
        invoice_id="INV-9001-RESCAN",
        date="2026-12-05",
        raw_text="OCR noisy read INV-9001-RESCAN ₹4,500",
        content_hash="SHA256-PHOTO-BYTES-001",
    )
    dup_by_upload_hash = evaluate_invoice(reuploaded_photo, state)
    assert dup_by_upload_hash.action == "BLOCK_DUPLICATE"
    assert dup_by_upload_hash.requires_owner_approval is False


def test_block_duplicate_against_pending_composite_or_hash_and_allow_distinct_po() -> None:
    state = _make_base_state()
    state.purchase_orders["PO-2026-105"] = PurchaseOrder(
        po_id="PO-2026-105",
        supplier_id="SUP-001",
        expected_amount=8500.0,
        items=["Mustard Oil 30L"],
        date="2026-12-06",
    )

    flagged_pending = _make_invoice(
        invoice_id="INV-9003",
        po_id="PO-2026-101",
        amount=5100.0,
        date="2026-12-02",
        raw_text="Shree Ganesh | INV-9003 | PO: PO-2026-101 | Total: ₹5,100",
    )
    duplicate_pending_copy = _make_invoice(
        invoice_id="INV-9003-COPY",
        po_id="PO-2026-101",
        amount=5100.0,
        date="2026-12-05",
        raw_text="Shree Ganesh | INV-9003 | PO: PO-2026-101 | Total: ₹5,100",
    )
    distinct_legit_bill = _make_invoice(
        invoice_id="INV-9005",
        po_id="PO-2026-105",
        amount=8500.0,
        date="2026-12-06",
        raw_text="Shree Ganesh | INV-9005 | PO: PO-2026-105 | Total: ₹8,500",
    )

    decisions, _ = evaluate_batch(
        [flagged_pending, duplicate_pending_copy, distinct_legit_bill],
        state,
    )
    assert [d.action for d in decisions] == [
        "FLAG_WRONG_AMOUNT",
        "BLOCK_DUPLICATE",
        "PAY",
    ]
    assert "queued for owner approval" in decisions[1].reason


def test_clear_pending_invoice_releases_rejected_fingerprints_and_preserves_shared() -> None:
    state = _make_base_state()
    flagged = _make_invoice(
        invoice_id="INV-9003",
        amount=5100.0,
        date="2026-12-02",
        raw_text="Shree Ganesh | INV-9003 | PO-2026-101 | Total: ₹5,100",
    )
    other_pending = _make_invoice(
        invoice_id="INV-9003-ALT",
        amount=5100.0,
        date="2026-12-02",
        raw_text="Shree Ganesh | INV-9003-ALT | PO-2026-101 | Total: ₹5,100",
    )
    record_pending_invoice(state, flagged)
    record_pending_invoice(state, other_pending)

    # Clearing flagged while other_pending remains must keep shared composite key but drop flagged's ID/hash
    clear_pending_invoice(state, flagged, remaining_pending=[other_pending])
    assert "INV-9003" not in state.pending_invoice_ids
    assert compute_composite_key(flagged) in state.pending_composite_keys
    assert compute_content_hash(flagged) not in state.pending_content_hashes

    # Clearing with no remaining pending invoices releases all fingerprints so a corrected bill passes
    clear_pending_invoice(state, other_pending, remaining_pending=[])
    assert state.pending_invoice_ids == set()
    assert state.pending_composite_keys == set()
    assert state.pending_content_hashes == set()

    corrected = _make_invoice(
        invoice_id="INV-9003-FIXED",
        amount=4500.0,
        date="2026-12-02",
        raw_text="Shree Ganesh | INV-9003-FIXED | PO-2026-101 | Total: ₹4,500",
    )
    assert evaluate_invoice(corrected, state).action == "PAY"
