"""Tests for the KiranaPay Guard ADK Workflow, HITL pause/resume, and tools."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from google.adk.apps import App
from google.adk.models.llm_request import LlmRequest
from google.adk.workflow import Workflow

from app.agent import (
    MODEL_NAME,
    MultilingualSummaryOutput,
    _fallback_summary_on_model_error,
    app as adk_app,
    root_agent,
)
from app.models import Invoice, LedgerState, PurchaseOrder, Supplier
from app.tools import (
    evaluate_invoice_policy_tool,
    localize_payment_alert,
    lookup_purchase_order,
    lookup_supplier_master,
)
from app.workflow_runner import WorkflowRunnerService

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load_ledger_state() -> LedgerState:
    with (DATA_DIR / "supplier_master.json").open("r", encoding="utf-8") as f:
        suppliers = {s["supplier_id"]: Supplier(**s) for s in json.load(f)}
    with (DATA_DIR / "purchase_orders.json").open("r", encoding="utf-8") as f:
        purchase_orders = {po["po_id"]: PurchaseOrder(**po) for po in json.load(f)}
    return LedgerState(suppliers=suppliers, purchase_orders=purchase_orders)


def _load_week1_invoices() -> list[Invoice]:
    with (DATA_DIR / "invoices_week1.json").open("r", encoding="utf-8") as f:
        return [Invoice(**item) for item in json.load(f)]


def test_adk_workflow_and_app_exports() -> None:
    assert isinstance(root_agent, Workflow)
    assert isinstance(adk_app, App)
    assert adk_app.name == "app"
    assert adk_app.resumability_config is not None
    assert adk_app.resumability_config.is_resumable is True
    assert "3.1" in MODEL_NAME


def test_workflow_pay_and_block_duplicate_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    service = WorkflowRunnerService()
    state = _load_ledger_state()
    invoices = _load_week1_invoices()

    # INV-9001: valid PAY
    pay_outcome = pytest.importorskip("asyncio").run(
        service.run_invoice(invoices[0], state, session_id="wf-test-pay", enable_llm_summary=False)
    )
    assert pay_outcome.paused is False
    assert pay_outcome.result is not None
    assert pay_outcome.result.decision["action"] == "PAY"
    assert pay_outcome.result.payment_receipt is not None
    assert pay_outcome.result.payment_receipt["mode"] == "mock_upi"

    # INV-9001 duplicate after marking paid
    state.paid_invoice_ids.add("INV-9001")
    dup_outcome = pytest.importorskip("asyncio").run(
        service.run_invoice(invoices[2], state, session_id="wf-test-dup", enable_llm_summary=False)
    )
    assert dup_outcome.paused is False
    assert dup_outcome.result is not None
    assert dup_outcome.result.decision["action"] == "BLOCK_DUPLICATE"
    assert dup_outcome.result.payment_receipt is None


def test_workflow_hitl_pause_and_resume_approve_and_reject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    service = WorkflowRunnerService()
    state = _load_ledger_state()
    invoices = _load_week1_invoices()

    # INV-9003 (wrong amount) pauses via RequestInput, then resumes with approve=True
    inv_9003 = invoices[3]
    paused_approve = asyncio.run(
        service.run_invoice(inv_9003, state, session_id="wf-hitl-approve", enable_llm_summary=False)
    )
    assert paused_approve.paused is True
    assert paused_approve.interrupt_id == "owner_approval_INV-9003"
    assert paused_approve.gate_result is not None
    assert paused_approve.gate_result.decision["action"] == "FLAG_WRONG_AMOUNT"

    resumed_approve = asyncio.run(
        service.resume_invoice(
            session_id="wf-hitl-approve",
            interrupt_id="owner_approval_INV-9003",
            approved=True,
            note="Owner verified revised qty",
        )
    )
    assert resumed_approve.paused is False
    assert resumed_approve.result is not None
    assert resumed_approve.result.owner_decision == "APPROVED_BY_OWNER"
    assert resumed_approve.result.status == "approved"
    assert resumed_approve.result.payment_receipt is not None
    assert resumed_approve.result.payment_receipt["mode"] == "mock_upi"

    # INV-9004 (bank change) pauses via RequestInput, keeps master read-only, resumes with approve=False
    inv_9004 = invoices[4]
    paused_reject = asyncio.run(
        service.run_invoice(inv_9004, state, session_id="wf-hitl-reject", enable_llm_summary=False)
    )
    assert paused_reject.paused is True
    assert paused_reject.interrupt_id == "owner_approval_INV-9004"
    assert paused_reject.gate_result is not None
    assert paused_reject.gate_result.decision["action"] == "QUARANTINE_BANK_CHANGE"

    resumed_reject = asyncio.run(
        service.resume_invoice(
            session_id="wf-hitl-reject",
            interrupt_id="owner_approval_INV-9004",
            approved=False,
            note="Fraud attempt confirmed",
        )
    )
    assert resumed_reject.paused is False
    assert resumed_reject.result is not None
    assert resumed_reject.result.owner_decision == "REJECTED_BY_OWNER"
    assert resumed_reject.result.status == "rejected"
    assert resumed_reject.result.payment_receipt is None


def test_adk_tools_return_structured_errors_on_bad_input() -> None:
    assert lookup_supplier_master("")["status"] == "error"
    assert lookup_supplier_master("SUP-999")["status"] == "error"
    assert lookup_supplier_master("SUP-001")["status"] == "success"

    assert lookup_purchase_order("")["status"] == "error"
    assert lookup_purchase_order("PO-MISSING")["status"] == "error"
    assert lookup_purchase_order("PO-2026-101")["status"] == "success"

    assert localize_payment_alert("fr", "PAY", "INV-1", "Test", 100.0)["status"] == "error"
    assert localize_payment_alert("hi", "INVALID", "INV-1", "Test", 100.0)["status"] == "error"
    assert localize_payment_alert("hi", "PAY", "INV-1", "Test", 100.0)["status"] == "success"

    assert evaluate_invoice_policy_tool("not-json")["status"] == "error"


def test_model_error_callback_returns_valid_fallback_schema() -> None:
    state = _load_ledger_state()
    inv = _load_week1_invoices()[0]
    ctx = MagicMock()
    ctx.state = {
        "gate_result": {
            "invoice": inv.model_dump(),
            "decision": {
                "invoice_id": inv.invoice_id,
                "action": "PAY",
                "reason": "Approved",
                "requires_owner_approval": False,
                "cash_flow_warning": False,
                "cash_flow_warning_message": None,
                "matched_po_amount": 4500.0,
                "remaining_budget": 10500.0,
                "projected_cash_balance": 15500.0,
            },
            "supplier_name": state.suppliers["SUP-001"].name,
            "supplier_upi_id": state.suppliers["SUP-001"].upi_id,
            "route_action": "PAY",
        },
        "final_action": "PAY",
        "payment_receipt": None,
        "owner_note": None,
    }
    resp = _fallback_summary_on_model_error(ctx, MagicMock(spec=LlmRequest), RuntimeError("503"))
    assert resp.content is not None
    parsed = MultilingualSummaryOutput.model_validate_json(resp.content.parts[0].text)
    assert "INV-9001" in parsed.summary_en
