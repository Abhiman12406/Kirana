"""ADK function tools for KiranaPay Guard (RP-1)."""

from __future__ import annotations

import json
from typing import Any

from google.adk.tools import ToolContext

from app.bhashini import VoiceTranslateRequest, translate_alert
from app.config import (
    DATA_DIR,
    load_purchase_orders_map,
    load_suppliers_map,
)
from app.models import Invoice, LanguageCode, LedgerState, PolicyAction
from app.policy_engine import evaluate_invoice

def lookup_supplier_master(supplier_id: str) -> dict[str, Any]:
    """Look up a verified supplier record in the read-only supplier master."""
    cleaned = supplier_id.strip()
    if not cleaned:
        return {
            "status": "error",
            "message": "supplier_id is empty. Ask for a valid supplier ID such as SUP-001.",
        }

    suppliers = load_suppliers_map()
    supplier = suppliers.get(cleaned)
    if supplier is None:
        return {
            "status": "error",
            "message": (
                f"Supplier '{cleaned}' was not found in the read-only supplier master. "
                "Do not alter or invent bank details."
            ),
        }

    return {"status": "success", "supplier": supplier.model_dump()}


def lookup_purchase_order(po_id: str) -> dict[str, Any]:
    """Look up a purchase order by PO ID for 2-way invoice matching."""
    cleaned = po_id.strip()
    if not cleaned:
        return {
            "status": "error",
            "message": "po_id is empty. Provide a purchase order ID such as PO-2026-101.",
        }

    purchase_orders = load_purchase_orders_map()
    po = purchase_orders.get(cleaned)
    if po is None:
        return {
            "status": "error",
            "message": f"Purchase order '{cleaned}' was not found.",
        }

    return {"status": "success", "purchase_order": po.model_dump()}


def localize_payment_alert(
    target_language: str,
    action: str,
    invoice_id: str,
    supplier_name: str,
    amount: float,
) -> dict[str, Any]:
    """Format or translate a plain-language payment alert in Hindi (hi), Marathi (mr), or English (en)."""
    lang = target_language.strip().lower()
    if lang not in ("hi", "mr", "en"):
        return {
            "status": "error",
            "message": f"Unsupported target_language '{target_language}'. Supported values are 'hi', 'mr', or 'en'.",
        }

    valid_actions = {
        "PAY",
        "BLOCK_DUPLICATE",
        "FLAG_WRONG_AMOUNT",
        "QUARANTINE_BANK_CHANGE",
        "HOLD_BUDGET_LIMIT",
        "APPROVED_BY_OWNER",
        "REJECTED_BY_OWNER",
    }
    if action not in valid_actions:
        return {
            "status": "error",
            "message": f"Unsupported action '{action}'. Must be one of {sorted(valid_actions)}.",
        }

    req = VoiceTranslateRequest(
        target_language=lang,  # type: ignore[arg-type]
        action=action,  # type: ignore[arg-type]
        invoice_id=invoice_id,
        supplier_name=supplier_name,
        amount=amount,
    )
    resp = translate_alert(req)
    return {
        "status": "success",
        "target_language": resp.target_language,
        "localized_text": resp.localized_text,
        "provider": resp.provider,
    }


def evaluate_invoice_policy_tool(invoice_json: str) -> dict[str, Any]:
    """Evaluate a JSON-encoded invoice through the deterministic 4-gate policy engine."""
    if not invoice_json.strip():
        return {"status": "error", "message": "invoice_json cannot be empty."}

    try:
        payload = json.loads(invoice_json)
        invoice = Invoice(**payload)
    except Exception as exc:
        return {
            "status": "error",
            "message": f"Invalid invoice JSON payload: {exc}",
        }

    state = LedgerState(
        suppliers=load_suppliers_map(),
        purchase_orders=load_purchase_orders_map(),
    )
    decision = evaluate_invoice(invoice, state)
    return {"status": "success", "decision": decision.model_dump()}


def list_week1_invoices_tool() -> dict[str, Any]:
    """Return the synthetic 1-week invoice batch metadata for inspection."""
    path = DATA_DIR / "invoices_week1.json"
    if not path.exists():
        return {"status": "error", "message": "invoices_week1.json dataset was not found."}
    with path.open("r", encoding="utf-8") as f:
        invoices = json.load(f)
    return {
        "status": "success",
        "count": len(invoices),
        "invoices": invoices,
    }


def get_ledger_snapshot(tool_context: ToolContext) -> dict[str, Any]:
    """Return the current workflow session state and master ledger overview."""
    suppliers = load_suppliers_map()
    purchase_orders = load_purchase_orders_map()
    ledger_data = tool_context.state.get("ledger_state")
    return {
        "status": "success",
        "supplier_count": len(suppliers),
        "purchase_order_count": len(purchase_orders),
        "session_ledger_state": ledger_data if isinstance(ledger_data, dict) else None,
        "last_gate_result": tool_context.state.get("gate_result"),
    }


def format_plain_decision_message(
    *,
    invoice: Invoice,
    action: PolicyAction | str,
    supplier_name: str,
    matched_po_amount: float | None = None,
    cash_flow_warning: bool = False,
    cash_flow_warning_message: str | None = None,
    payment_mode: str | None = None,
    transaction_id: str | None = None,
    note: str | None = None,
) -> str:
    """Build deterministic plain-language English audit message for an invoice outcome."""
    if action == "PAY":
        tx_part = f" via {payment_mode} (ID: {transaction_id})" if transaction_id else ""
        msg = (
            f"Paid ₹{invoice.amount:,.2f} to {supplier_name} for {invoice.invoice_id} "
            f"(matched {invoice.po_id}){tx_part}."
        )
        if cash_flow_warning and cash_flow_warning_message:
            msg += f" Note: {cash_flow_warning_message}"
        return msg

    if action == "APPROVED_BY_OWNER":
        tx_part = f" via {payment_mode} (ID: {transaction_id})" if transaction_id else ""
        msg = (
            f"Owner approved {invoice.invoice_id} for {supplier_name}: "
            f"paid ₹{invoice.amount:,.2f}{tx_part}."
        )
        if note:
            msg += f" Note: {note}"
        return msg

    if action == "REJECTED_BY_OWNER":
        msg = (
            f"Owner rejected {invoice.invoice_id} for {supplier_name} "
            f"(₹{invoice.amount:,.2f}). No payment sent."
        )
        if note:
            msg += f" Note: {note}"
        return msg

    if action == "BLOCK_DUPLICATE":
        return (
            f"Blocked duplicate invoice {invoice.invoice_id} from {supplier_name} "
            f"(₹{invoice.amount:,.2f} already paid)."
        )

    if action == "FLAG_WRONG_AMOUNT":
        expected = f"₹{matched_po_amount:,.2f}" if matched_po_amount is not None else "unknown PO amount"
        return (
            f"Flagged {invoice.invoice_id} from {supplier_name}: billed ₹{invoice.amount:,.2f} "
            f"instead of {expected}. Waiting for owner review."
        )

    if action == "QUARANTINE_BANK_CHANGE":
        return (
            f"Quarantined {invoice.invoice_id} from {supplier_name} (₹{invoice.amount:,.2f}): "
            "unverified bank account change detected. Master supplier record kept read-only."
        )

    return (
        f"Held {invoice.invoice_id} from {supplier_name} (₹{invoice.amount:,.2f}): "
        "weekly budget limit reached. Waiting for owner override."
    )


def build_localized_summary(
    *,
    invoice: Invoice,
    action: str,
    supplier_name: str,
    language: LanguageCode,
) -> tuple[str, str]:
    """Generate localized message and provider via Bhashini or deterministic templates."""
    resp = translate_alert(
        VoiceTranslateRequest(
            target_language=language,
            action=action,  # type: ignore[arg-type]
            invoice_id=invoice.invoice_id,
            supplier_name=supplier_name,
            amount=invoice.amount,
        )
    )
    return resp.localized_text, resp.provider
