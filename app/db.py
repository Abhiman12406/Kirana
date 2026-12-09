"""Data access & persistence layer with Supabase support and local in-memory fallback."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
import weakref
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.config import (
    DATA_DIR,
    load_purchase_orders_map,
    load_suppliers_map,
)
from app.models import (
    Invoice,
    LanguageCode,
    LedgerState,
    PolicyAction,
    PolicyDecision,
    PurchaseOrder,
    Supplier,
)
from app.payment_sandbox import PaymentReceipt
from app.policy_engine import (
    apply_paid_invoice,
    clear_pending_invoice,
    format_cash_flow_warning,
    record_pending_invoice,
)
from app.tools import build_localized_summary, format_plain_decision_message
from app.workflow_runner import WorkflowRunOutcome, _run_coro_sync, workflow_service

logger = logging.getLogger(__name__)


class ProcessedInvoiceRecord(BaseModel):
    """Persisted invoice evaluation record with ADK workflow trace metadata."""

    record_id: int
    invoice: Invoice
    decision: PolicyDecision
    status: str = "processed"
    owner_decision: Literal["APPROVED_BY_OWNER", "REJECTED_BY_OWNER"] | None = None
    payment_receipt: PaymentReceipt | None = None
    session_id: str | None = None
    interrupt_id: str | None = None
    workflow_nodes: list[str] = Field(default_factory=list)
    summary_provider: str | None = None
    localized_message: str | None = None
    risk_explanation: str | None = None


class PaymentLogEntry(BaseModel):
    """Plain-language audit log entry."""

    id: int
    invoice_id: str
    supplier_id: str
    action: str
    amount: float = 0.0
    transaction_id: str | None = None
    payment_mode: str | None = None
    plain_language_message: str
    language: LanguageCode = "en"
    created_at: str


class MetricsSummary(BaseModel):
    """Comparison metrics against a manual shop-owner baseline."""

    total_invoices: int
    auto_paid_count: int
    blocked_duplicates: int
    flagged_wrong_amount: int
    quarantined_bank_changes: int
    held_budget_limit: int
    pending_owner_approval: int
    agent_accuracy_pct: float
    rule_compliance_pct: float
    fraud_and_duplicates_caught: int
    manual_baseline_accuracy_pct: float = 66.7
    manual_baseline_fraud_caught: int = 1
    weekly_budget_cap: float
    spent_this_week: float
    remaining_budget: float
    cash_balance: float
    cash_safety_threshold: float
    cash_flow_warning_active: bool


def _summary_node_name(summary_provider: str | None) -> str:
    return (
        "multilingual_explainer_agent"
        if summary_provider == "gemini_llm_agent"
        else "deterministic_summary_node"
    )


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected JSON array in {path}")
    return data


class Store:
    """Thread-safe-enough hackathon store with optional Supabase write-through."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = data_dir
        self.suppliers: dict[str, Supplier] = {}
        self.purchase_orders: dict[str, PurchaseOrder] = {}
        self.records: list[ProcessedInvoiceRecord] = []
        self.logs: list[PaymentLogEntry] = []
        self.ledger_state: LedgerState = self._build_initial_state()
        self._next_record_id = 1
        self._next_log_id = 1
        self._pending_sessions: dict[int, tuple[str, str]] = {}
        self._locks_by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )
        self._supabase = self._init_supabase()

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._locks_by_loop.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._locks_by_loop[loop] = lock
        return lock

    def _init_supabase(self) -> Any | None:
        url = os.getenv("SUPABASE_URL", "").strip()
        key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        if not url or not key or "your-project" in url or "your-service-role-key" in key:
            return None
        try:
            from supabase import create_client

            return create_client(url, key)
        except Exception:
            return None

    def _build_initial_state(self) -> LedgerState:
        self.suppliers = load_suppliers_map(self.data_dir)
        self.purchase_orders = load_purchase_orders_map(self.data_dir)

        return LedgerState(
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
        )

    def load_week1_invoices(self) -> list[Invoice]:
        raw = _load_json(self.data_dir / "invoices_week1.json")
        return [Invoice(**item) for item in raw]

    def _persist_supabase_invoice(self, rec: ProcessedInvoiceRecord) -> None:
        if self._supabase is None:
            return
        try:
            self._supabase.table("invoices").insert(
                {
                    "invoice_id": rec.invoice.invoice_id,
                    "po_id": rec.invoice.po_id,
                    "supplier_id": rec.invoice.supplier_id,
                    "language": rec.invoice.language,
                    "format": rec.invoice.format,
                    "raw_text": rec.invoice.raw_text,
                    "amount": rec.invoice.amount,
                    "bank_account": rec.invoice.bank_account,
                    "invoice_date": rec.invoice.date,
                    "decision": rec.owner_decision or rec.decision.action,
                    "reason": rec.decision.reason,
                    "cash_flow_warning": rec.decision.cash_flow_warning,
                    "status": rec.status,
                }
            ).execute()
        except Exception as exc:
            # Keep demo resilient if Supabase is unreachable, but log the failure for auditability
            logger.warning("Failed to persist invoice %s to Supabase: %s", rec.invoice.invoice_id, exc)

    def _persist_supabase_log(self, entry: PaymentLogEntry) -> None:
        if self._supabase is None:
            return
        try:
            self._supabase.table("payment_logs").insert(
                {
                    "invoice_id": entry.invoice_id,
                    "supplier_id": entry.supplier_id,
                    "action": entry.action,
                    "amount": entry.amount,
                    "transaction_id": entry.transaction_id,
                    "payment_mode": entry.payment_mode,
                    "plain_language_message": entry.plain_language_message,
                    "language": entry.language,
                }
            ).execute()
        except Exception as exc:
            logger.warning("Failed to persist payment log for %s to Supabase: %s", entry.invoice_id, exc)

    def _append_log(
        self,
        *,
        invoice_id: str,
        supplier_id: str,
        action: str,
        amount: float,
        plain_language_message: str,
        language: LanguageCode,
        transaction_id: str | None = None,
        payment_mode: str | None = None,
    ) -> PaymentLogEntry:
        entry = PaymentLogEntry(
            id=self._next_log_id,
            invoice_id=invoice_id,
            supplier_id=supplier_id,
            action=action,
            amount=amount,
            transaction_id=transaction_id,
            payment_mode=payment_mode,
            plain_language_message=plain_language_message,
            language=language,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._next_log_id += 1
        self.logs.append(entry)
        self._persist_supabase_log(entry)
        return entry

    def _record_workflow_outcome(
        self,
        inv: Invoice,
        working_state: LedgerState,
        *,
        record_id: int,
        outcome: WorkflowRunOutcome,
    ) -> ProcessedInvoiceRecord:
        """Persist a WorkflowRunOutcome (paused or completed) into records and logs."""
        receipt: PaymentReceipt | None = None
        if outcome.paused:
            if outcome.gate_result is None or outcome.interrupt_id is None:
                raise RuntimeError(
                    f"Workflow paused for {inv.invoice_id} without gate_result or interrupt_id."
                )
            dec = PolicyDecision(**outcome.gate_result.decision)
            supplier_name = outcome.gate_result.supplier_name
            status = "pending_approval"
            self._pending_sessions[record_id] = (outcome.session_id, outcome.interrupt_id)
            record_pending_invoice(working_state, inv)
            msg = format_plain_decision_message(
                invoice=inv,
                action=dec.action,
                supplier_name=supplier_name,
                matched_po_amount=dec.matched_po_amount,
                cash_flow_warning=dec.cash_flow_warning,
                cash_flow_warning_message=dec.cash_flow_warning_message,
            )
            localized_msg, summary_provider = build_localized_summary(
                invoice=inv,
                action=dec.action,
                supplier_name=supplier_name,
                language=inv.language,
            )
            risk_explanation = dec.reason
            workflow_nodes = [
                "START",
                "ingest_invoice_node",
                "evaluate_policy_gates",
                "request_owner_approval",
            ]
        else:
            if outcome.result is None:
                raise RuntimeError(f"Workflow finished for {inv.invoice_id} without a result.")
            dec = PolicyDecision(**outcome.result.decision)
            if outcome.result.payment_receipt is not None:
                receipt = PaymentReceipt(**outcome.result.payment_receipt)
            status = outcome.result.status
            msg = outcome.result.plain_language_message
            localized_msg = outcome.result.localized_message
            summary_provider = outcome.result.summary_provider
            risk_explanation = outcome.result.risk_explanation

            branch_node = (
                "execute_payment_node" if dec.action == "PAY" else "record_blocked_node"
            )
            workflow_nodes = [
                "START",
                "ingest_invoice_node",
                "evaluate_policy_gates",
                branch_node,
                "route_summary_mode",
                _summary_node_name(summary_provider),
                "finalize_workflow_output",
            ]

            if dec.action == "PAY":
                apply_paid_invoice(working_state, inv)

        rec = ProcessedInvoiceRecord(
            record_id=record_id,
            invoice=inv,
            decision=dec,
            status=status,
            payment_receipt=receipt,
            session_id=outcome.session_id,
            interrupt_id=outcome.interrupt_id,
            workflow_nodes=workflow_nodes,
            summary_provider=summary_provider,
            localized_message=localized_msg,
            risk_explanation=risk_explanation,
        )
        self._next_record_id += 1
        self.records.append(rec)
        self._persist_supabase_invoice(rec)

        self._append_log(
            invoice_id=inv.invoice_id,
            supplier_id=inv.supplier_id,
            action=dec.action,
            amount=inv.amount if dec.action == "PAY" else 0.0,
            plain_language_message=msg,
            language=inv.language,
            transaction_id=receipt.transaction_id if receipt else None,
            payment_mode=receipt.mode if receipt else None,
        )
        return rec

    async def _execute_and_record_invoice_async(
        self,
        inv: Invoice,
        working_state: LedgerState,
        *,
        session_prefix: str,
        enable_llm_summary: bool = True,
    ) -> ProcessedInvoiceRecord:
        record_id = self._next_record_id
        session_id = f"{session_prefix}-rec-{record_id}-{inv.invoice_id}"
        outcome = await workflow_service.run_invoice(
            inv,
            working_state,
            session_id=session_id,
            enable_llm_summary=enable_llm_summary,
        )
        return self._record_workflow_outcome(
            inv,
            working_state,
            record_id=record_id,
            outcome=outcome,
        )

    async def run_week_batch_async(
        self,
        *,
        weekly_budget_cap: float = 15000.0,
        cash_balance: float = 20000.0,
        cash_safety_threshold: float = 5000.0,
        hold_on_cash_floor: bool = False,
    ) -> list[ProcessedInvoiceRecord]:
        """Reset state and evaluate the 1-week synthetic invoice batch on the active event loop."""
        async with self._get_lock():
            working_state = self._build_initial_state()
            working_state.weekly_budget_cap = weekly_budget_cap
            working_state.cash_balance = cash_balance
            working_state.cash_safety_threshold = cash_safety_threshold
            working_state.hold_on_cash_floor = hold_on_cash_floor

            invoices = self.load_week1_invoices()
            batch_id = uuid.uuid4().hex[:8]

            self.records = []
            self.logs = []
            self._pending_sessions = {}
            self._next_record_id = 1
            self._next_log_id = 1

            for inv in invoices:
                await self._execute_and_record_invoice_async(
                    inv,
                    working_state,
                    session_prefix=f"batch-{batch_id}",
                )

            self.ledger_state = working_state
            return self.records

    def run_week_batch(
        self,
        *,
        weekly_budget_cap: float = 15000.0,
        cash_balance: float = 20000.0,
        cash_safety_threshold: float = 5000.0,
        hold_on_cash_floor: bool = False,
    ) -> list[ProcessedInvoiceRecord]:
        """Reset state and evaluate the 1-week synthetic invoice batch via ADK Workflow."""
        return _run_coro_sync(
            self.run_week_batch_async(
                weekly_budget_cap=weekly_budget_cap,
                cash_balance=cash_balance,
                cash_safety_threshold=cash_safety_threshold,
                hold_on_cash_floor=hold_on_cash_floor,
            )
        )

    async def evaluate_single_invoice_async(
        self,
        inv: Invoice,
        *,
        enable_llm_summary: bool = True,
    ) -> ProcessedInvoiceRecord:
        """Evaluate a live ad-hoc invoice against the current ledger state on the active loop."""
        async with self._get_lock():
            live_id = uuid.uuid4().hex[:8]
            return await self._execute_and_record_invoice_async(
                inv,
                self.ledger_state,
                session_prefix=f"live-{live_id}",
                enable_llm_summary=enable_llm_summary,
            )

    def evaluate_single_invoice(
        self,
        inv: Invoice,
        *,
        enable_llm_summary: bool = True,
    ) -> ProcessedInvoiceRecord:
        """Evaluate a live ad-hoc invoice against the current ledger state via ADK Workflow."""
        return _run_coro_sync(
            self.evaluate_single_invoice_async(
                inv,
                enable_llm_summary=enable_llm_summary,
            )
        )

    def find_record(self, invoice_id: str) -> ProcessedInvoiceRecord | None:
        """Find a processed invoice record by invoice_id (preferring pending_approval)."""
        matches = [r for r in self.records if r.invoice.invoice_id == invoice_id]
        if not matches:
            return None
        for rec in matches:
            if rec.status == "pending_approval":
                return rec
        return matches[-1]

    async def apply_owner_decision_async(
        self,
        invoice_id: str,
        *,
        approved: bool,
        note: str | None = None,
    ) -> ProcessedInvoiceRecord:
        """Resume the paused ADK Workflow HITL session on the active event loop."""
        async with self._get_lock():
            rec = self.find_record(invoice_id)
            if rec is None:
                raise KeyError(f"Invoice {invoice_id} not found. Run the weekly batch first.")
            if rec.status != "pending_approval":
                raise ValueError(f"Invoice {invoice_id} is not pending owner approval (status={rec.status}).")

            if approved and rec.invoice.amount > self.ledger_state.cash_balance:
                raise ValueError(
                    f"Insufficient shop cash balance (₹{self.ledger_state.cash_balance:,.2f}) "
                    f"to approve {invoice_id} (₹{rec.invoice.amount:,.2f})."
                )

            pending = self._pending_sessions.pop(rec.record_id, None)
            if pending is None:
                raise RuntimeError(f"No paused ADK Workflow session found for {invoice_id}.")

            session_id, interrupt_id = pending
            outcome = await workflow_service.resume_invoice(
                session_id=session_id,
                interrupt_id=interrupt_id,
                approved=approved,
                note=note,
            )
            if outcome.result is None:
                raise RuntimeError(f"Resumed ADK Workflow for {invoice_id} did not produce a final result.")

            result = outcome.result
            receipt = PaymentReceipt(**result.payment_receipt) if result.payment_receipt else None
            rec.owner_decision = result.owner_decision
            rec.status = result.status
            rec.payment_receipt = receipt
            rec.summary_provider = result.summary_provider
            rec.localized_message = result.localized_message
            rec.risk_explanation = result.risk_explanation

            for node_name in (
                "process_owner_decision",
                "route_summary_mode",
                _summary_node_name(result.summary_provider),
                "finalize_workflow_output",
            ):
                if node_name not in rec.workflow_nodes:
                    rec.workflow_nodes.append(node_name)

            if approved:
                apply_paid_invoice(self.ledger_state, rec.invoice, clamp_cash_balance=True)
                if self.ledger_state.cash_balance < self.ledger_state.cash_safety_threshold:
                    rec.decision.cash_flow_warning = True
                    rec.decision.cash_flow_warning_message = format_cash_flow_warning(
                        rec.invoice.amount,
                        self.ledger_state.cash_balance,
                        self.ledger_state.cash_safety_threshold,
                    )

            remaining_pending = [
                r.invoice for r in self.records if r.status == "pending_approval"
            ]
            clear_pending_invoice(self.ledger_state, rec.invoice, remaining_pending)

            plain_msg = result.plain_language_message
            if approved and rec.decision.cash_flow_warning and rec.decision.cash_flow_warning_message:
                plain_msg = f"{plain_msg} Note: {rec.decision.cash_flow_warning_message}"

            self._persist_supabase_invoice(rec)
            self._append_log(
                invoice_id=rec.invoice.invoice_id,
                supplier_id=rec.invoice.supplier_id,
                action=result.owner_decision or ("APPROVED_BY_OWNER" if approved else "REJECTED_BY_OWNER"),
                amount=rec.invoice.amount if approved else 0.0,
                plain_language_message=plain_msg,
                language=rec.invoice.language,
                transaction_id=receipt.transaction_id if receipt else None,
                payment_mode=receipt.mode if receipt else None,
            )

            return rec

    def apply_owner_decision(
        self,
        invoice_id: str,
        *,
        approved: bool,
        note: str | None = None,
    ) -> ProcessedInvoiceRecord:
        """Resume the paused ADK Workflow HITL session with owner approval or rejection."""
        return _run_coro_sync(
            self.apply_owner_decision_async(
                invoice_id,
                approved=approved,
                note=note,
            )
        )

    def _is_record_rule_compliant(self, rec: ProcessedInvoiceRecord) -> bool:
        """Verify policy invariants on a processed invoice record (no unauthorized payouts)."""
        action = rec.decision.action
        if action == "PAY":
            if rec.decision.requires_owner_approval or rec.payment_receipt is None:
                return False
            if rec.payment_receipt.amount <= 0:
                return False
            po = self.purchase_orders.get(rec.invoice.po_id)
            supplier = self.suppliers.get(rec.invoice.supplier_id)
            if po is None or supplier is None or supplier.status != "verified":
                return False
            if po.supplier_id != rec.invoice.supplier_id:
                return False
            if abs(rec.invoice.amount - po.expected_amount) > 0.01:
                return False
            return rec.invoice.bank_account == supplier.bank_account

        if action == "BLOCK_DUPLICATE":
            return rec.payment_receipt is None and rec.status != "approved"

        # FLAG_WRONG_AMOUNT, QUARANTINE_BANK_CHANGE, HOLD_BUDGET_LIMIT
        if not rec.decision.requires_owner_approval:
            return False
        if rec.owner_decision == "APPROVED_BY_OWNER":
            return rec.status == "approved" and rec.payment_receipt is not None
        return rec.payment_receipt is None and rec.status in ("pending_approval", "rejected")

    def compute_metrics(self) -> MetricsSummary:
        total = len(self.records)
        counts: dict[PolicyAction, int] = {
            "PAY": 0,
            "BLOCK_DUPLICATE": 0,
            "FLAG_WRONG_AMOUNT": 0,
            "QUARANTINE_BANK_CHANGE": 0,
            "HOLD_BUDGET_LIMIT": 0,
        }
        matched_expected = 0
        expected_total = 0
        compliant_count = 0
        pending = 0
        cash_warning_active = False

        for rec in self.records:
            counts[rec.decision.action] += 1
            if rec.invoice.expected_outcome is not None:
                expected_total += 1
                if rec.invoice.expected_outcome == rec.decision.action:
                    matched_expected += 1
            if self._is_record_rule_compliant(rec):
                compliant_count += 1
            if rec.status == "pending_approval":
                pending += 1
            if rec.decision.cash_flow_warning:
                cash_warning_active = True

        accuracy = (
            round((matched_expected / expected_total) * 100, 1)
            if expected_total > 0
            else 0.0
        )
        rule_compliance = (
            round((compliant_count / total) * 100, 1)
            if total > 0
            else 0.0
        )
        fraud_caught = (
            counts["BLOCK_DUPLICATE"]
            + counts["FLAG_WRONG_AMOUNT"]
            + counts["QUARANTINE_BANK_CHANGE"]
        )
        remaining_budget = max(
            0.0, self.ledger_state.weekly_budget_cap - self.ledger_state.spent_this_week
        )
        if self.ledger_state.cash_balance < self.ledger_state.cash_safety_threshold:
            cash_warning_active = True

        return MetricsSummary(
            total_invoices=total,
            auto_paid_count=counts["PAY"],
            blocked_duplicates=counts["BLOCK_DUPLICATE"],
            flagged_wrong_amount=counts["FLAG_WRONG_AMOUNT"],
            quarantined_bank_changes=counts["QUARANTINE_BANK_CHANGE"],
            held_budget_limit=counts["HOLD_BUDGET_LIMIT"],
            pending_owner_approval=pending,
            agent_accuracy_pct=accuracy,
            rule_compliance_pct=rule_compliance,
            fraud_and_duplicates_caught=fraud_caught,
            weekly_budget_cap=self.ledger_state.weekly_budget_cap,
            spent_this_week=self.ledger_state.spent_this_week,
            remaining_budget=remaining_budget,
            cash_balance=self.ledger_state.cash_balance,
            cash_safety_threshold=self.ledger_state.cash_safety_threshold,
            cash_flow_warning_active=cash_warning_active,
        )


store = Store()
