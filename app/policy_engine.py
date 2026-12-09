"""Deterministic 4-Gate Fraud, Matching, and Budget Policy Engine."""

from __future__ import annotations

import hashlib
import re
import unicodedata

from app.invoice_parser import extract_amounts_from_text, extract_bank_accounts_from_text
from app.models import Invoice, LedgerState, PolicyDecision, PurchaseOrder, Supplier

AMOUNT_TOLERANCE = 0.01


def _normalize_token(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().upper()


def _normalize_date(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def _normalize_text_for_hash(text: str) -> str:
    """Normalize Unicode, whitespace, and case so re-formatted bills hash identically."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip().casefold()


def compute_composite_key(invoice: Invoice) -> str:
    """Build a normalized composite fingerprint from supplier_id, po_id, amount, and date."""
    return (
        f"{_normalize_token(invoice.supplier_id)}|"
        f"{_normalize_token(invoice.po_id)}|"
        f"{invoice.amount:.2f}|"
        f"{_normalize_date(invoice.date)}"
    )


def _compute_raw_text_hash(raw_text: str) -> str | None:
    normalized_text = _normalize_text_for_hash(raw_text)
    if not normalized_text:
        return None
    return hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()


def compute_content_hash(invoice: Invoice) -> str | None:
    """Compute a normalized SHA-256 content hash from raw_text or explicit content_hash."""
    raw_hash = _compute_raw_text_hash(invoice.raw_text)
    if raw_hash is not None:
        return raw_hash
    if invoice.content_hash and invoice.content_hash.strip():
        return invoice.content_hash.strip().casefold()
    return None


def collect_content_hashes(invoice: Invoice) -> set[str]:
    """Collect normalized raw_text SHA-256 and any explicit uploaded content_hash."""
    hashes: set[str] = set()
    raw_hash = _compute_raw_text_hash(invoice.raw_text)
    if raw_hash is not None:
        hashes.add(raw_hash)
    if invoice.content_hash and invoice.content_hash.strip():
        hashes.add(invoice.content_hash.strip().casefold())
    return hashes


def record_paid_invoice(state: LedgerState, invoice: Invoice) -> None:
    """Record an invoice's ID, composite key, and content hashes as paid."""
    state.paid_invoice_ids.add(invoice.invoice_id)
    state.paid_composite_keys.add(compute_composite_key(invoice))
    state.paid_content_hashes.update(collect_content_hashes(invoice))


def apply_paid_invoice(
    state: LedgerState,
    invoice: Invoice,
    *,
    clamp_cash_balance: bool = False,
) -> None:
    """Record an invoice as paid and update weekly spend and cash balance."""
    record_paid_invoice(state, invoice)
    state.spent_this_week += invoice.amount
    new_cash = state.cash_balance - invoice.amount
    state.cash_balance = max(0.0, new_cash) if clamp_cash_balance else new_cash


def format_cash_flow_warning(
    amount: float,
    projected_cash: float,
    threshold: float,
) -> str:
    """Format the standard cash-flow safety threshold warning message."""
    return (
        f"Cash-flow warning: paying ₹{amount:,.2f} leaves ₹{projected_cash:,.2f}, "
        f"below safety threshold of ₹{threshold:,.2f}."
    )


def record_pending_invoice(state: LedgerState, invoice: Invoice) -> None:
    """Record an invoice's ID, composite key, and content hashes as pending approval."""
    state.pending_invoice_ids.add(invoice.invoice_id)
    state.pending_composite_keys.add(compute_composite_key(invoice))
    state.pending_content_hashes.update(collect_content_hashes(invoice))


def clear_pending_invoice(
    state: LedgerState,
    invoice: Invoice,
    remaining_pending: list[Invoice] | None = None,
) -> None:
    """Remove pending invoice fingerprints unless still referenced by another pending invoice."""
    remaining = remaining_pending or []
    remaining_ids = {_normalize_token(inv.invoice_id) for inv in remaining}
    remaining_composites = {compute_composite_key(inv) for inv in remaining}
    remaining_hashes: set[str] = set()
    for inv in remaining:
        remaining_hashes.update(collect_content_hashes(inv))

    if _normalize_token(invoice.invoice_id) not in remaining_ids:
        state.pending_invoice_ids.discard(invoice.invoice_id)
    comp_key = compute_composite_key(invoice)
    if comp_key not in remaining_composites:
        state.pending_composite_keys.discard(comp_key)
    for content_hash in collect_content_hashes(invoice):
        if content_hash not in remaining_hashes:
            state.pending_content_hashes.discard(content_hash)


def _has_invoice_id(invoice_id: str, pool: set[str]) -> bool:
    if invoice_id in pool:
        return True
    normalized = _normalize_token(invoice_id)
    return any(_normalize_token(existing) == normalized for existing in pool)


def _build_decision(
    invoice: Invoice,
    state: LedgerState,
    *,
    action: str,
    reason: str,
    requires_owner_approval: bool = False,
    cash_flow_warning: bool = False,
    cash_flow_warning_message: str | None = None,
    matched_po_amount: float | None = None,
    apply_spend: bool = False,
) -> PolicyDecision:
    spend = invoice.amount if apply_spend else 0.0
    remaining_budget = max(0.0, state.weekly_budget_cap - (state.spent_this_week + spend))
    projected_cash = state.cash_balance - spend

    return PolicyDecision(
        invoice_id=invoice.invoice_id,
        action=action,  # type: ignore[arg-type]
        reason=reason,
        requires_owner_approval=requires_owner_approval,
        cash_flow_warning=cash_flow_warning,
        cash_flow_warning_message=cash_flow_warning_message,
        matched_po_amount=matched_po_amount,
        remaining_budget=remaining_budget,
        projected_cash_balance=projected_cash,
    )


def _check_duplicate_gate(invoice: Invoice, state: LedgerState) -> PolicyDecision | None:
    """Gate 1: Block exact ID, composite key, or content-hash replays against paid/pending bills."""
    composite_key = compute_composite_key(invoice)
    checks = (
        (
            _has_invoice_id(invoice.invoice_id, state.paid_invoice_ids),
            "this invoice ID has already been paid.",
        ),
        (
            _has_invoice_id(invoice.invoice_id, state.pending_invoice_ids),
            "this invoice ID is already queued for owner approval.",
        ),
        (
            composite_key in state.paid_composite_keys,
            f"composite match ({invoice.supplier_id}, {invoice.po_id}, ₹{invoice.amount:,.2f}, {invoice.date}) "
            "has already been paid.",
        ),
        (
            composite_key in state.pending_composite_keys,
            f"composite match ({invoice.supplier_id}, {invoice.po_id}, ₹{invoice.amount:,.2f}, {invoice.date}) "
            "is already queued for owner approval.",
        ),
    )
    for matched, detail in checks:
        if matched:
            return _build_decision(
                invoice,
                state,
                action="BLOCK_DUPLICATE",
                reason=f"Blocked duplicate invoice {invoice.invoice_id}: {detail}",
            )

    content_hashes = collect_content_hashes(invoice)
    for hash_pool, status_phrase in (
        (state.paid_content_hashes, "has already been paid."),
        (state.pending_content_hashes, "is already queued for owner approval."),
    ):
        matched_hash = next((h for h in sorted(content_hashes) if h in hash_pool), None)
        if matched_hash is not None:
            return _build_decision(
                invoice,
                state,
                action="BLOCK_DUPLICATE",
                reason=(
                    f"Blocked duplicate invoice {invoice.invoice_id}: "
                    f"matching bill content hash ({matched_hash[:12]}) {status_phrase}"
                ),
            )

    return None


def _check_po_gate(
    invoice: Invoice,
    state: LedgerState,
) -> tuple[PurchaseOrder | None, PolicyDecision | None]:
    """Gate 2: Verify PO existence, supplier match, and billed/raw-text amount match."""
    po = state.purchase_orders.get(invoice.po_id)
    if po is None:
        return None, _build_decision(
            invoice,
            state,
            action="FLAG_WRONG_AMOUNT",
            reason=f"Purchase order {invoice.po_id} was not found for invoice {invoice.invoice_id}.",
            requires_owner_approval=True,
        )

    if po.supplier_id != invoice.supplier_id:
        return None, _build_decision(
            invoice,
            state,
            action="FLAG_WRONG_AMOUNT",
            reason=(
                f"Invoice {invoice.invoice_id} supplier {invoice.supplier_id} "
                f"does not match PO {po.po_id} supplier {po.supplier_id}."
            ),
            requires_owner_approval=True,
            matched_po_amount=po.expected_amount,
        )

    if abs(invoice.amount - po.expected_amount) > AMOUNT_TOLERANCE:
        return None, _build_decision(
            invoice,
            state,
            action="FLAG_WRONG_AMOUNT",
            reason=(
                f"Amount mismatch on {invoice.invoice_id}: billed ₹{invoice.amount:,.2f} "
                f"vs PO {po.po_id} expected ₹{po.expected_amount:,.2f}."
            ),
            requires_owner_approval=True,
            matched_po_amount=po.expected_amount,
        )

    for raw_text_amount in extract_amounts_from_text(invoice.raw_text):
        if abs(raw_text_amount - invoice.amount) > AMOUNT_TOLERANCE:
            return None, _build_decision(
                invoice,
                state,
                action="FLAG_WRONG_AMOUNT",
                reason=(
                    f"Document mismatch on {invoice.invoice_id}: raw invoice text states ₹{raw_text_amount:,.2f} "
                    f"which conflicts with submitted amount ₹{invoice.amount:,.2f}."
                ),
                requires_owner_approval=True,
                matched_po_amount=po.expected_amount,
            )

    return po, None


def _check_bank_gate(
    invoice: Invoice,
    state: LedgerState,
    po: PurchaseOrder,
) -> tuple[Supplier | None, PolicyDecision | None]:
    """Gate 3: Verify supplier status and bank account against the read-only master."""
    supplier = state.suppliers.get(invoice.supplier_id)
    if supplier is None or supplier.status != "verified":
        return None, _build_decision(
            invoice,
            state,
            action="QUARANTINE_BANK_CHANGE",
            reason=(
                f"Supplier {invoice.supplier_id} is missing or unverified in the read-only master."
            ),
            requires_owner_approval=True,
            matched_po_amount=po.expected_amount,
        )

    for raw_text_bank in extract_bank_accounts_from_text(invoice.raw_text):
        if raw_text_bank != supplier.bank_account:
            return None, _build_decision(
                invoice,
                state,
                action="QUARANTINE_BANK_CHANGE",
                reason=(
                    f"Quarantined {invoice.invoice_id}: raw invoice text requests bank account {raw_text_bank}, "
                    f"which does not match verified master account {supplier.bank_account} for {supplier.name}. "
                    "Master record kept read-only."
                ),
                requires_owner_approval=True,
                matched_po_amount=po.expected_amount,
            )

    if invoice.bank_account != supplier.bank_account:
        return None, _build_decision(
            invoice,
            state,
            action="QUARANTINE_BANK_CHANGE",
            reason=(
                f"Quarantined {invoice.invoice_id}: bank account {invoice.bank_account} does not match "
                f"verified master account {supplier.bank_account} for {supplier.name}. "
                "Master record kept read-only."
            ),
            requires_owner_approval=True,
            matched_po_amount=po.expected_amount,
        )

    return supplier, None


def _check_budget_gate(
    invoice: Invoice,
    state: LedgerState,
    po: PurchaseOrder,
    supplier: Supplier,
) -> PolicyDecision:
    """Gate 4: Enforce weekly budget cap and cash-flow safety threshold."""
    projected_spend = state.spent_this_week + invoice.amount
    if projected_spend > state.weekly_budget_cap:
        return _build_decision(
            invoice,
            state,
            action="HOLD_BUDGET_LIMIT",
            reason=(
                f"Held {invoice.invoice_id} (₹{invoice.amount:,.2f}): weekly spend would reach "
                f"₹{projected_spend:,.2f}, exceeding weekly budget cap of ₹{state.weekly_budget_cap:,.2f}."
            ),
            requires_owner_approval=True,
            matched_po_amount=po.expected_amount,
        )

    projected_cash = state.cash_balance - invoice.amount
    cash_warning = projected_cash < state.cash_safety_threshold
    cash_warning_msg = (
        format_cash_flow_warning(invoice.amount, projected_cash, state.cash_safety_threshold)
        if cash_warning
        else None
    )

    if cash_warning and state.hold_on_cash_floor:
        return _build_decision(
            invoice,
            state,
            action="HOLD_BUDGET_LIMIT",
            reason=f"Held {invoice.invoice_id} (₹{invoice.amount:,.2f}): {cash_warning_msg}",
            requires_owner_approval=True,
            cash_flow_warning=True,
            cash_flow_warning_message=cash_warning_msg,
            matched_po_amount=po.expected_amount,
        )

    return _build_decision(
        invoice,
        state,
        action="PAY",
        reason=(
            f"Approved {invoice.invoice_id} for ₹{invoice.amount:,.2f} to {supplier.name} "
            f"(matched {po.po_id} and verified bank account)."
        ),
        cash_flow_warning=cash_warning,
        cash_flow_warning_message=cash_warning_msg,
        matched_po_amount=po.expected_amount,
        apply_spend=True,
    )


def evaluate_invoice(invoice: Invoice, state: LedgerState) -> PolicyDecision:
    """Evaluate an invoice through the 4 deterministic policy gates.

    Gate 1: Duplicate invoice ID, composite key, and content-hash blocking
    Gate 2: PO 2-way match (existence, supplier match, amount match)
    Gate 3: Read-only supplier master bank-detail verification
    Gate 4: Weekly budget cap & cash-flow safety threshold guardrail
    """
    duplicate_decision = _check_duplicate_gate(invoice, state)
    if duplicate_decision is not None:
        return duplicate_decision

    po, po_decision = _check_po_gate(invoice, state)
    if po_decision is not None or po is None:
        assert po_decision is not None
        return po_decision

    supplier, bank_decision = _check_bank_gate(invoice, state, po)
    if bank_decision is not None or supplier is None:
        assert bank_decision is not None
        return bank_decision

    return _check_budget_gate(invoice, state, po, supplier)


def evaluate_batch(
    invoices: list[Invoice],
    initial_state: LedgerState,
) -> tuple[list[PolicyDecision], LedgerState]:
    """Evaluate a sequence of invoices, advancing a working copy of LedgerState on PAY."""
    working_state = initial_state.model_copy(deep=True)
    decisions: list[PolicyDecision] = []

    for invoice in invoices:
        decision = evaluate_invoice(invoice, working_state)
        decisions.append(decision)
        if decision.action == "PAY":
            apply_paid_invoice(working_state, invoice)
        elif decision.requires_owner_approval:
            record_pending_invoice(working_state, invoice)

    return decisions, working_state
