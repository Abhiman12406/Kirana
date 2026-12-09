"""Pydantic data models for KiranaPay Guard (RP-1)."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

LanguageCode = Literal["hi", "mr", "en"]
InvoiceFormat = Literal["typed_text", "scan", "photo"]
PolicyAction = Literal[
    "PAY",
    "BLOCK_DUPLICATE",
    "FLAG_WRONG_AMOUNT",
    "QUARANTINE_BANK_CHANGE",
    "HOLD_BUDGET_LIMIT",
]


class Supplier(BaseModel):
    """Read-only verified supplier master record."""

    supplier_id: str
    name: str
    language: LanguageCode
    bank_account: str
    upi_id: str
    status: str = "verified"


class PurchaseOrder(BaseModel):
    """Shop owner purchase order used for 2-way invoice matching."""

    po_id: str
    supplier_id: str
    expected_amount: float = Field(ge=0)
    items: list[str] = Field(default_factory=list)
    date: str


class Invoice(BaseModel):
    """Incoming supplier invoice in Hindi, Marathi, or English."""

    invoice_id: str = Field(min_length=1, max_length=64)
    po_id: str = Field(min_length=1, max_length=64)
    supplier_id: str = Field(min_length=1, max_length=64)
    language: LanguageCode
    format: InvoiceFormat
    raw_text: str = Field(max_length=20_000)
    amount: float = Field(ge=0)
    bank_account: str = Field(max_length=64)
    date: str = Field(min_length=1, max_length=32)
    expected_outcome: PolicyAction | None = None
    content_hash: str | None = Field(default=None, max_length=128)


class LedgerState(BaseModel):
    """Current shop ledger state passed into the 4-gate policy engine."""

    suppliers: dict[str, Supplier]
    purchase_orders: dict[str, PurchaseOrder]
    paid_invoice_ids: set[str] = Field(default_factory=set)
    pending_invoice_ids: set[str] = Field(default_factory=set)
    paid_composite_keys: set[str] = Field(default_factory=set)
    pending_composite_keys: set[str] = Field(default_factory=set)
    paid_content_hashes: set[str] = Field(default_factory=set)
    pending_content_hashes: set[str] = Field(default_factory=set)
    weekly_budget_cap: float = Field(default=15000.0, ge=0)
    spent_this_week: float = Field(default=0.0, ge=0)
    cash_balance: float = Field(default=20000.0, ge=0)
    cash_safety_threshold: float = Field(default=5000.0, ge=0)
    hold_on_cash_floor: bool = False


class PolicyDecision(BaseModel):
    """Deterministic output from the 4-gate policy engine."""

    invoice_id: str
    action: PolicyAction
    reason: str
    requires_owner_approval: bool = False
    cash_flow_warning: bool = False
    cash_flow_warning_message: str | None = None
    matched_po_amount: float | None = None
    remaining_budget: float
    projected_cash_balance: float
