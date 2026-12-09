"""ADK Graph Workflow Agent for KiranaPay Guard (RP-1)."""

from __future__ import annotations

import json
import os
from typing import Any, Literal

from dotenv import load_dotenv
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.context import Context
from google.adk.apps import App, ResumabilityConfig
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.models import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.workflow import Workflow
from google.genai import types
from pydantic import BaseModel, Field

from app.config import has_llm_credentials, load_purchase_orders_map, load_suppliers_map
from app.models import Invoice, LedgerState, PolicyDecision
from app.payment_sandbox import PaymentReceipt, execute_test_payment
from app.policy_engine import evaluate_invoice
from app.tools import (
    build_localized_summary,
    evaluate_invoice_policy_tool,
    format_plain_decision_message,
    get_ledger_snapshot,
    list_week1_invoices_tool,
    localize_payment_alert,
    lookup_purchase_order,
    lookup_supplier_master,
)

load_dotenv()

MODEL_NAME = os.getenv("MODEL_NAME", "gemini-3.1-flash-lite")


def _create_gemini_model() -> Gemini:
    """Create a Gemini model instance configured with bounded retries."""
    return Gemini(
        model=MODEL_NAME,
        retry_options=types.HttpRetryOptions(attempts=1),
    )


_HTTP_CONFIG = types.GenerateContentConfig(
    http_options=types.HttpOptions(timeout=6_000),
)


class GateEvaluationResult(BaseModel):
    """Structured output produced by the deterministic 4-gate policy node."""

    invoice: dict[str, Any]
    decision: dict[str, Any]
    supplier_name: str
    supplier_upi_id: str | None = None
    route_action: Literal["PAY", "BLOCK_DUPLICATE", "NEEDS_APPROVAL"]


class MultilingualSummaryOutput(BaseModel):
    """Structured plain-language explanation in English and the invoice's language."""

    summary_en: str = Field(description="Concise plain-language audit summary in English.")
    summary_localized: str = Field(
        description="Plain-language audit summary in the invoice's target language (hi, mr, or en)."
    )
    risk_explanation: str = Field(
        description="Short explanation of why the payment was approved, blocked, flagged, quarantined, or held."
    )


class WorkflowInvoiceResult(BaseModel):
    """Final structured workflow output for a processed (or resumed) invoice."""

    invoice: dict[str, Any]
    decision: dict[str, Any]
    status: str
    owner_decision: Literal["APPROVED_BY_OWNER", "REJECTED_BY_OWNER"] | None = None
    payment_receipt: dict[str, Any] | None = None
    plain_language_message: str
    localized_message: str
    summary_provider: str
    risk_explanation: str


def _extract_text_from_input(node_input: Any) -> str:
    if isinstance(node_input, str):
        return node_input
    if isinstance(node_input, dict):
        return json.dumps(node_input)
    if isinstance(node_input, types.Content) and node_input.parts:
        parts_text = [p.text for p in node_input.parts if getattr(p, "text", None)]
        return "\n".join(parts_text)
    return str(node_input or "")


def _build_deterministic_summary_from_state(state: Any) -> dict[str, Any]:
    gate = GateEvaluationResult(**state["gate_result"])
    invoice = Invoice(**gate.invoice)
    decision = PolicyDecision(**gate.decision)
    receipt_raw = state.get("payment_receipt")
    receipt = PaymentReceipt(**receipt_raw) if isinstance(receipt_raw, dict) else None
    final_action = state.get("final_action", decision.action)
    owner_note = state.get("owner_note")

    summary_en = format_plain_decision_message(
        invoice=invoice,
        action=final_action,
        supplier_name=gate.supplier_name,
        matched_po_amount=decision.matched_po_amount,
        cash_flow_warning=decision.cash_flow_warning,
        cash_flow_warning_message=decision.cash_flow_warning_message,
        payment_mode=receipt.mode if receipt else None,
        transaction_id=receipt.transaction_id if receipt else None,
        note=owner_note,
    )
    localized_text, provider = build_localized_summary(
        invoice=invoice,
        action=final_action,
        supplier_name=gate.supplier_name,
        language=invoice.language,
    )
    return {
        "summary_en": summary_en,
        "summary_localized": localized_text,
        "risk_explanation": decision.reason,
        "summary_provider": provider,
    }


def _fallback_summary_on_model_error(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
    error: Exception,
) -> LlmResponse:
    """Gracefully fall back to deterministic templates if Gemini is unreachable or misconfigured."""
    del llm_request, error
    fallback = _build_deterministic_summary_from_state(callback_context.state)
    payload = MultilingualSummaryOutput(
        summary_en=fallback["summary_en"],
        summary_localized=fallback["summary_localized"],
        risk_explanation=fallback["risk_explanation"],
    )
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part(text=payload.model_dump_json())],
        )
    )


def _fallback_assistant_on_model_error(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
    error: Exception,
) -> LlmResponse:
    """Provide a helpful offline response if Gemini is unavailable or not configured."""
    del llm_request
    callback_context.state["assistant_fallback"] = True
    invoices_info = list_week1_invoices_tool()
    count = invoices_info.get("count", 0)
    reason = (
        f"Gemini model ({MODEL_NAME}) is temporarily unavailable ({type(error).__name__})"
        if has_llm_credentials()
        else "no GEMINI_API_KEY configured"
    )
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[
                types.Part(
                    text=(
                        f"KiranaPay Guard workflow is running in deterministic fallback mode ({reason}). "
                        f"Loaded {count} synthetic week-1 invoices and read-only supplier master. "
                        "Use the dashboard or POST /api/run-week to execute the 4-gate workflow, "
                        "or pass an invoice JSON payload directly to the workflow."
                    )
                )
            ],
        )
    )


# ---------------------------------------------------------------------------
# Workflow Function Nodes
# ---------------------------------------------------------------------------


def ingest_invoice_node(ctx: Context, node_input: Any) -> Event:
    """Parse incoming user/API payload and route either to invoice gating or assistant chat."""
    del ctx
    raw_text = _extract_text_from_input(node_input).strip()

    parsed: dict[str, Any] | None = None
    if raw_text.startswith("{"):
        try:
            candidate = json.loads(raw_text)
            if isinstance(candidate, dict) and "invoice" in candidate:
                parsed = candidate
        except json.JSONDecodeError:
            parsed = None

    if parsed is None:
        return Event(output={"query": raw_text}, route="CHAT_QUERY")

    invoice = Invoice(**parsed["invoice"])
    if "ledger_state" in parsed and isinstance(parsed["ledger_state"], dict):
        ledger = LedgerState(**parsed["ledger_state"])
    else:
        ledger = LedgerState(
            suppliers=load_suppliers_map(),
            purchase_orders=load_purchase_orders_map(),
        )

    enable_llm_summary = bool(parsed.get("enable_llm_summary", True))
    state_payload = {
        "invoice": invoice.model_dump(),
        "ledger_state": ledger.model_dump(mode="json"),
        "enable_llm_summary": enable_llm_summary,
        "owner_decision": None,
        "owner_note": None,
        "payment_receipt": None,
    }
    return Event(
        output={"invoice_id": invoice.invoice_id, "po_id": invoice.po_id},
        route="EVALUATE_INVOICE",
        state=state_payload,
    )


def evaluate_policy_gates(ctx: Context, node_input: dict[str, Any]) -> Event:
    """Run the deterministic 4-gate fraud, PO-matching, bank-check, and budget engine."""
    del node_input
    invoice = Invoice(**ctx.state["invoice"])
    ledger = LedgerState(**ctx.state["ledger_state"])

    decision = evaluate_invoice(invoice, ledger)
    supplier = ledger.suppliers.get(invoice.supplier_id)
    supplier_name = supplier.name if supplier else invoice.supplier_id
    supplier_upi = supplier.upi_id if supplier else None

    if decision.action == "PAY":
        route_action: Literal["PAY", "BLOCK_DUPLICATE", "NEEDS_APPROVAL"] = "PAY"
    elif decision.action == "BLOCK_DUPLICATE":
        route_action = "BLOCK_DUPLICATE"
    else:
        route_action = "NEEDS_APPROVAL"

    gate_result = GateEvaluationResult(
        invoice=invoice.model_dump(),
        decision=decision.model_dump(),
        supplier_name=supplier_name,
        supplier_upi_id=supplier_upi,
        route_action=route_action,
    )
    return Event(
        output=gate_result.model_dump(),
        route=route_action,
        state={"gate_result": gate_result.model_dump()},
    )


def execute_payment_node(ctx: Context, node_input: dict[str, Any]) -> Event:
    """Execute an approved payout in Stripe Test Mode or local Mock UPI sandbox."""
    del node_input
    gate = GateEvaluationResult(**ctx.state["gate_result"])
    invoice = Invoice(**gate.invoice)

    receipt = execute_test_payment(
        invoice_id=invoice.invoice_id,
        supplier_id=invoice.supplier_id,
        amount=invoice.amount,
        upi_id=gate.supplier_upi_id,
    )
    receipt_dump = receipt.model_dump()
    return Event(
        output={"action": "PAY", "status": "processed", "payment_receipt": receipt_dump},
        state={
            "payment_receipt": receipt_dump,
            "final_action": "PAY",
            "final_status": "processed",
        },
    )


def record_blocked_node(ctx: Context, node_input: dict[str, Any]) -> Event:
    """Record a blocked duplicate invoice without executing any payout."""
    del ctx, node_input
    return Event(
        output={"action": "BLOCK_DUPLICATE", "status": "processed", "payment_receipt": None},
        state={
            "payment_receipt": None,
            "final_action": "BLOCK_DUPLICATE",
            "final_status": "processed",
        },
    )


def request_owner_approval(ctx: Context, node_input: dict[str, Any]):
    """Pause the ADK Workflow via RequestInput for explicit shop-owner approval or rejection."""
    del node_input
    gate = GateEvaluationResult(**ctx.state["gate_result"])
    invoice_id = gate.invoice["invoice_id"]
    reason = gate.decision["reason"]

    yield RequestInput(
        interrupt_id=f"owner_approval_{invoice_id}",
        message=f"Owner approval required for {invoice_id}: {reason}",
        payload=gate.model_dump(),
    )


def process_owner_decision(ctx: Context, node_input: Any) -> Event:
    """Resume after owner HITL decision: execute test payment if approved, else reject."""
    gate = GateEvaluationResult(**ctx.state["gate_result"])
    invoice = Invoice(**gate.invoice)

    reply = node_input
    if isinstance(reply, dict) and "result" in reply and isinstance(reply["result"], str):
        try:
            reply = json.loads(reply["result"])
        except json.JSONDecodeError:
            pass

    approved = False
    note: str | None = None
    if isinstance(reply, dict):
        approved = bool(reply.get("approved", False))
        raw_note = reply.get("note")
        note = str(raw_note) if raw_note is not None else None
    elif isinstance(reply, str):
        approved = "approve" in reply.lower() or reply.strip().lower() == "true"

    if approved:
        receipt = execute_test_payment(
            invoice_id=invoice.invoice_id,
            supplier_id=invoice.supplier_id,
            amount=invoice.amount,
            upi_id=gate.supplier_upi_id,
        )
        receipt_dump = receipt.model_dump()
        return Event(
            output={
                "action": "APPROVED_BY_OWNER",
                "status": "approved",
                "owner_decision": "APPROVED_BY_OWNER",
                "payment_receipt": receipt_dump,
            },
            state={
                "payment_receipt": receipt_dump,
                "final_action": "APPROVED_BY_OWNER",
                "final_status": "approved",
                "owner_decision": "APPROVED_BY_OWNER",
                "owner_note": note,
            },
        )

    return Event(
        output={
            "action": "REJECTED_BY_OWNER",
            "status": "rejected",
            "owner_decision": "REJECTED_BY_OWNER",
            "payment_receipt": None,
        },
        state={
            "payment_receipt": None,
            "final_action": "REJECTED_BY_OWNER",
            "final_status": "rejected",
            "owner_decision": "REJECTED_BY_OWNER",
            "owner_note": note,
        },
    )


def route_summary_mode(ctx: Context, node_input: dict[str, Any]) -> Event:
    """Route summary generation to Gemini LlmAgent when configured, else deterministic templates."""
    del node_input
    gate = GateEvaluationResult(**ctx.state["gate_result"])
    payload = {
        "invoice": gate.invoice,
        "decision": gate.decision,
        "supplier_name": gate.supplier_name,
        "final_action": ctx.state.get("final_action", gate.decision["action"]),
        "final_status": ctx.state.get("final_status", "processed"),
        "owner_note": ctx.state.get("owner_note"),
        "payment_receipt": ctx.state.get("payment_receipt"),
    }
    enable_llm = bool(ctx.state.get("enable_llm_summary", True))
    route = "LLM_SUMMARY" if (enable_llm and has_llm_credentials()) else "TEMPLATE_SUMMARY"
    return Event(output=payload, route=route)


def deterministic_summary_node(ctx: Context, node_input: dict[str, Any]) -> Event:
    """Generate deterministic EN + localized summary via Bhashini/local templates."""
    del node_input
    summary = _build_deterministic_summary_from_state(ctx.state)
    return Event(output=summary, state={"summary_provider": summary["summary_provider"]})


def finalize_workflow_output(ctx: Context, node_input: Any):
    """Assemble the final WorkflowInvoiceResult and emit both user message and structured output."""
    gate = GateEvaluationResult(**ctx.state["gate_result"])
    deterministic = _build_deterministic_summary_from_state(ctx.state)

    summary_en = deterministic["summary_en"]
    summary_localized = deterministic["summary_localized"]
    risk_explanation = deterministic["risk_explanation"]
    summary_provider = deterministic["summary_provider"]

    parsed_input = node_input
    if isinstance(node_input, types.Content):
        raw = _extract_text_from_input(node_input).strip()
        if raw.startswith("{"):
            try:
                parsed_input = json.loads(raw)
            except json.JSONDecodeError:
                parsed_input = None

    if isinstance(parsed_input, dict) and "summary_en" in parsed_input:
        summary_en = str(parsed_input.get("summary_en") or summary_en)
        summary_localized = str(parsed_input.get("summary_localized") or summary_localized)
        risk_explanation = str(parsed_input.get("risk_explanation") or risk_explanation)
        if "summary_provider" in parsed_input:
            summary_provider = str(parsed_input["summary_provider"])
        elif has_llm_credentials() and bool(ctx.state.get("enable_llm_summary", True)):
            summary_provider = "gemini_llm_agent"

    result = WorkflowInvoiceResult(
        invoice=gate.invoice,
        decision=gate.decision,
        status=str(ctx.state.get("final_status", "processed")),
        owner_decision=ctx.state.get("owner_decision"),
        payment_receipt=ctx.state.get("payment_receipt"),
        plain_language_message=summary_en,
        localized_message=summary_localized,
        summary_provider=summary_provider,
        risk_explanation=risk_explanation,
    )
    yield Event(message=summary_en)
    yield Event(output=result.model_dump())


# ---------------------------------------------------------------------------
# LLM Agent Nodes
# ---------------------------------------------------------------------------

multilingual_explainer_agent = LlmAgent(
    name="multilingual_explainer_agent",
    model=_create_gemini_model(),
    mode="single_turn",
    description="Formats plain-language English and Hindi/Marathi/English payment audit summaries.",
    instruction=(
        "You are KiranaPay Guard's plain-language audit narrator for small shop owners in India. "
        "Given the JSON invoice decision payload in the user message, produce:\n"
        "1. `summary_en`: clear, accurate 1-2 sentence English audit log entry stating the action, "
        "invoice ID, supplier name, amount in ₹, and transaction ID if paid.\n"
        "2. `summary_localized`: clear translation of that summary in the invoice's `language` "
        "(`hi` for Hindi, `mr` for Marathi, `en` for English).\n"
        "3. `risk_explanation`: concise explanation of the policy gate outcome. "
        "Never alter numbers, invoice IDs, or bank details."
    ),
    output_schema=MultilingualSummaryOutput,
    generate_content_config=_HTTP_CONFIG,
    on_model_error_callback=_fallback_summary_on_model_error,
)

assistant_agent = LlmAgent(
    name="kiranapay_assistant",
    model=_create_gemini_model(),
    mode="single_turn",
    description="Answers shop-owner queries about suppliers, POs, invoices, and 4-gate policy checks.",
    instruction=(
        "You are KiranaPay Guard, an autonomous supplier payment assistant for small shops. "
        "Use your tools to inspect the read-only supplier master, purchase orders, week-1 invoices, "
        "or run deterministic 4-gate policy evaluations. Never invent bank details or modify supplier master data. "
        "Respond concisely in the user's language (Hindi, Marathi, or English)."
    ),
    tools=[
        lookup_supplier_master,
        lookup_purchase_order,
        localize_payment_alert,
        evaluate_invoice_policy_tool,
        list_week1_invoices_tool,
        get_ledger_snapshot,
    ],
    generate_content_config=_HTTP_CONFIG,
    on_model_error_callback=_fallback_assistant_on_model_error,
)


# ---------------------------------------------------------------------------
# Graph Workflow & ADK App
# ---------------------------------------------------------------------------

root_agent = Workflow(
    name="kiranapay_guard_workflow",
    description=(
        "Hybrid ADK graph workflow for KiranaPay Guard: deterministic 4-gate policy validation, "
        "RequestInput HITL owner approvals, sandbox payment execution, and multilingual audit narration."
    ),
    edges=[
        ("START", ingest_invoice_node),
        (
            ingest_invoice_node,
            {
                "CHAT_QUERY": assistant_agent,
                "EVALUATE_INVOICE": evaluate_policy_gates,
            },
        ),
        (
            evaluate_policy_gates,
            {
                "PAY": execute_payment_node,
                "BLOCK_DUPLICATE": record_blocked_node,
                "NEEDS_APPROVAL": request_owner_approval,
            },
        ),
        (request_owner_approval, process_owner_decision),
        (execute_payment_node, route_summary_mode),
        (record_blocked_node, route_summary_mode),
        (process_owner_decision, route_summary_mode),
        (
            route_summary_mode,
            {
                "LLM_SUMMARY": multilingual_explainer_agent,
                "TEMPLATE_SUMMARY": deterministic_summary_node,
            },
        ),
        (multilingual_explainer_agent, finalize_workflow_output),
        (deterministic_summary_node, finalize_workflow_output),
    ],
)

app = App(
    name="app",
    root_agent=root_agent,
    resumability_config=ResumabilityConfig(is_resumable=True),
)

_NODE_METADATA: dict[str, tuple[str, str, str]] = {
    "START": ("START", "entry", "Resumable ADK App entrypoint"),
    "ingest_invoice_node": (
        "Ingest & Route",
        "router",
        "Parses invoice JSON or routes chat query to assistant",
    ),
    "kiranapay_assistant": (
        "kiranapay_assistant",
        "llm_agent",
        "Answers shop-owner queries using read-only supplier, PO, and policy tools",
    ),
    "evaluate_policy_gates": (
        "4-Gate Policy Engine",
        "gate",
        "Duplicate -> PO 2-Way Match -> Master Bank -> Budget & Cash Floor",
    ),
    "execute_payment_node": (
        "Execute Sandbox Payout",
        "executor",
        "Stripe Test Mode / Mock UPI payout",
    ),
    "record_blocked_node": (
        "Block Duplicate",
        "guard",
        "Halts duplicate invoice with ₹0 sent",
    ),
    "request_owner_approval": (
        "HITL RequestInput Pause",
        "interrupt",
        "Suspends ADK session via RequestInput for explicit owner review",
    ),
    "process_owner_decision": (
        "Resume Owner Decision",
        "resume",
        "Resumes paused session to execute payment or reject",
    ),
    "route_summary_mode": (
        "Summary Mode Router",
        "router",
        "Chooses Gemini explainer or deterministic Bhashini templates",
    ),
    "multilingual_explainer_agent": (
        "multilingual_explainer_agent",
        "llm_agent",
        "Multilingual audit narrator",
    ),
    "deterministic_summary_node": (
        "Deterministic Summary",
        "template",
        "Offline-safe EN + HI/MR plain-language narrator",
    ),
    "finalize_workflow_output": (
        "Finalize Audit Output",
        "exit",
        "Emits structured WorkflowInvoiceResult and audit entry",
    ),
}


def _workflow_node_id(node: Any) -> str:
    if isinstance(node, str):
        return node
    if hasattr(node, "name") and isinstance(node.name, str):
        return node.name
    if hasattr(node, "__name__"):
        return str(node.__name__)
    return str(node)


def build_workflow_topology() -> dict[str, Any]:
    """Introspect the live ADK Workflow edges and tools into a serializable topology dict."""
    edges_out: list[dict[str, str | None]] = []
    seen_nodes: list[str] = []

    def _register(node_id: str) -> None:
        if node_id not in seen_nodes:
            seen_nodes.append(node_id)

    for source_raw, target_spec in root_agent.edges:
        source_id = _workflow_node_id(source_raw)
        _register(source_id)
        if isinstance(target_spec, dict):
            for condition, target_raw in target_spec.items():
                target_id = _workflow_node_id(target_raw)
                _register(target_id)
                edges_out.append(
                    {"source": source_id, "target": target_id, "condition": str(condition)}
                )
        else:
            target_id = _workflow_node_id(target_spec)
            _register(target_id)
            condition = "HITL_RESUME" if source_id == "request_owner_approval" else None
            edges_out.append({"source": source_id, "target": target_id, "condition": condition})

    nodes_out: list[dict[str, str]] = []
    for node_id in seen_nodes:
        label, kind, desc = _NODE_METADATA.get(
            node_id, (node_id, "node", f"ADK workflow node {node_id}")
        )
        nodes_out.append(
            {"id": node_id, "label": label, "kind": kind, "description": desc}
        )

    tool_names = [getattr(t, "__name__", str(t)) for t in (assistant_agent.tools or [])]
    return {
        "workflow_name": root_agent.name,
        "description": root_agent.description or "",
        "resumable": bool(app.resumability_config and app.resumability_config.is_resumable),
        "model": MODEL_NAME,
        "llm_configured": has_llm_credentials(),
        "nodes": nodes_out,
        "edges": edges_out,
        "assistant_tools": tool_names,
    }
