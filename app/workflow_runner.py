"""ADK InMemoryRunner bridge for executing and resuming KiranaPay Guard Workflows."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import re
from typing import Any

from google.adk.events.event import Event
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import BaseModel, Field

from app.agent import (
    MODEL_NAME,
    GateEvaluationResult,
    WorkflowInvoiceResult,
    app as adk_app,
    has_llm_credentials,
)
from app.invoice_parser import detect_invoice_language
from app.models import Invoice, LanguageCode, LedgerState
from app.tools import (
    list_week1_invoices_tool,
    localize_payment_alert,
    lookup_purchase_order,
    lookup_supplier_master,
)


class WorkflowRunOutcome(BaseModel):
    """Normalized outcome from running or resuming an ADK Workflow session."""

    session_id: str
    paused: bool
    interrupt_id: str | None = None
    gate_result: GateEvaluationResult | None = None
    result: WorkflowInvoiceResult | None = None


class ChatToolCall(BaseModel):
    """Recorded tool invocation from the assistant agent or deterministic fallback."""

    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)


class AgentChatOutcome(BaseModel):
    """Structured response from querying the KiranaPay assistant workflow."""

    session_id: str
    reply: str
    provider: str
    model: str
    tool_calls: list[ChatToolCall] = Field(default_factory=list)


class WorkflowRunnerService:
    """Manages ADK InMemoryRunner sessions for invoice evaluation and HITL approval."""

    def __init__(self) -> None:
        self.runner = InMemoryRunner(app=adk_app)
        self.app_name = adk_app.name

    async def _ensure_session(self, *, user_id: str, session_id: str) -> None:
        existing = await self.runner.session_service.get_session(
            app_name=self.app_name,
            user_id=user_id,
            session_id=session_id,
        )
        if existing is None:
            await self.runner.session_service.create_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id,
            )

    async def run_invoice(
        self,
        invoice: Invoice,
        ledger_state: LedgerState,
        *,
        session_id: str,
        user_id: str = "shop_owner",
        enable_llm_summary: bool = True,
    ) -> WorkflowRunOutcome:
        """Start an ADK Workflow session for a single invoice."""
        await self._ensure_session(user_id=user_id, session_id=session_id)

        payload = {
            "invoice": invoice.model_dump(mode="json"),
            "ledger_state": ledger_state.model_dump(mode="json"),
            "enable_llm_summary": enable_llm_summary,
        }
        message = types.Content(
            role="user",
            parts=[types.Part(text=json.dumps(payload))],
        )

        events: list[Event] = [
            event
            async for event in self.runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=message,
            )
        ]
        return await self._parse_outcome(session_id=session_id, user_id=user_id, events=events)

    async def resume_invoice(
        self,
        *,
        session_id: str,
        interrupt_id: str,
        approved: bool,
        note: str | None = None,
        user_id: str = "shop_owner",
    ) -> WorkflowRunOutcome:
        """Resume a paused ADK Workflow session with the shop owner's HITL decision."""
        response_payload = {"approved": approved, "note": note}
        resume_message = types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id=interrupt_id,
                        name="adk_request_input",
                        response={"result": json.dumps(response_payload)},
                    )
                )
            ],
        )

        events: list[Event] = [
            event
            async for event in self.runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=resume_message,
            )
        ]
        return await self._parse_outcome(session_id=session_id, user_id=user_id, events=events)

    async def _parse_outcome(
        self,
        *,
        session_id: str,
        user_id: str,
        events: list[Event],
    ) -> WorkflowRunOutcome:
        interrupt_id: str | None = None
        gate_result: GateEvaluationResult | None = None
        final_result: WorkflowInvoiceResult | None = None

        for event in events:
            if event.long_running_tool_ids:
                interrupt_id = next(iter(event.long_running_tool_ids))
            else:
                for fc in event.get_function_calls():
                    if fc.name == "adk_request_input" and fc.id:
                        interrupt_id = fc.id

            if isinstance(event.output, dict):
                if "route_action" in event.output and "decision" in event.output:
                    gate_result = GateEvaluationResult(**event.output)
                elif "plain_language_message" in event.output and "decision" in event.output:
                    final_result = WorkflowInvoiceResult(**event.output)

        if gate_result is None:
            session = await self.runner.session_service.get_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id,
            )
            if session and isinstance(session.state.get("gate_result"), dict):
                gate_result = GateEvaluationResult(**session.state["gate_result"])

        return WorkflowRunOutcome(
            session_id=session_id,
            paused=interrupt_id is not None and final_result is None,
            interrupt_id=interrupt_id,
            gate_result=gate_result,
            result=final_result,
        )

    async def run_chat(
        self,
        *,
        message: str,
        session_id: str,
        user_id: str = "shop_owner",
        live_context: dict[str, Any] | None = None,
    ) -> AgentChatOutcome:
        """Route a natural-language query through the ADK assistant branch or deterministic tool fallback."""
        await self._ensure_session(user_id=user_id, session_id=session_id)

        if has_llm_credentials():
            # Prevent crafted JSON payloads in chat from hijacking ingest_invoice_node's EVALUATE_INVOICE route.
            safe_chat_text = f"Chat query: {message}" if message.lstrip().startswith("{") else message
            content = types.Content(
                role="user",
                parts=[types.Part(text=safe_chat_text)],
            )
            events: list[Event] = [
                event
                async for event in self.runner.run_async(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=content,
                )
            ]
            session = await self.runner.session_service.get_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id,
            )
            used_fallback = bool(session and session.state.get("assistant_fallback"))
            if session and "assistant_fallback" in session.state:
                session.state["assistant_fallback"] = False

            tool_calls = _extract_chat_tool_calls(events)
            reply_parts: list[str] = []
            for event in events:
                if event.author == "kiranapay_assistant" and event.content and event.content.parts:
                    for part in event.content.parts:
                        if getattr(part, "text", None):
                            reply_parts.append(part.text)
            reply_text = "\n".join(reply_parts).strip()
            if reply_text and not used_fallback:
                return AgentChatOutcome(
                    session_id=session_id,
                    reply=reply_text,
                    provider="gemini_llm_agent",
                    model=MODEL_NAME,
                    tool_calls=tool_calls,
                )

        reply, tool_calls = _run_deterministic_assistant_tools(
            message=message,
            live_context=live_context or {},
        )
        return AgentChatOutcome(
            session_id=session_id,
            reply=reply,
            provider="deterministic_tool_router",
            model=MODEL_NAME,
            tool_calls=tool_calls,
        )


def _extract_chat_tool_calls(events: list[Event]) -> list[ChatToolCall]:
    calls_by_id: dict[str, ChatToolCall] = {}
    ordered: list[ChatToolCall] = []

    for event in events:
        for fc in event.get_function_calls():
            call = ChatToolCall(name=fc.name, args=dict(fc.args or {}))
            if fc.id:
                calls_by_id[fc.id] = call
            ordered.append(call)
        for fr in event.get_function_responses():
            target = calls_by_id.get(fr.id) if fr.id else None
            if target is not None and isinstance(fr.response, dict):
                target.result = dict(fr.response)

    return ordered


def _detect_chat_language(message: str) -> LanguageCode:
    lower = message.lower()
    if "मराठी" in message or re.search(r"\b(marathi|mr)\b", lower):
        return "mr"
    if "हिंदी" in message or "हिन्दी" in message or re.search(r"\b(hindi|hi)\b", lower):
        return "hi"
    return detect_invoice_language(message)


def _format_supplier_finding(sup: dict[str, Any], lang: LanguageCode) -> str:
    if lang == "hi":
        return (
            f"सत्यापित सप्लायर {sup['supplier_id']} ({sup['name']}): "
            f"बैंक `{sup['bank_account']}`, UPI `{sup['upi_id']}`, स्थिति `{sup['status']}`।"
        )
    if lang == "mr":
        return (
            f"पडताळलेला पुरवठादार {sup['supplier_id']} ({sup['name']}): "
            f"बँक `{sup['bank_account']}`, UPI `{sup['upi_id']}`, स्थिती `{sup['status']}`."
        )
    return (
        f"Verified supplier {sup['supplier_id']} ({sup['name']}): "
        f"bank `{sup['bank_account']}`, UPI `{sup['upi_id']}`, status `{sup['status']}`."
    )


def _format_po_finding(po: dict[str, Any], lang: LanguageCode) -> str:
    items_str = ", ".join(po["items"])
    if lang == "hi":
        return f"PO {po['po_id']} ({po['supplier_id']}): अपेक्षित राशि ₹{po['expected_amount']:,.2f} ({items_str})।"
    if lang == "mr":
        return f"PO {po['po_id']} ({po['supplier_id']}): अपेक्षित रक्कम ₹{po['expected_amount']:,.2f} ({items_str})."
    return f"PO {po['po_id']} for {po['supplier_id']}: expected ₹{po['expected_amount']:,.2f} ({items_str})."


def _format_ledger_finding(snapshot: dict[str, Any], lang: LanguageCode) -> str:
    if lang == "hi":
        return (
            f"लाइव खाता स्थिति: {snapshot['processed_records']} बिल प्रोसेस हुए, "
            f"{snapshot['pending_owner_approval']} मालिक की मंजूरी के लिए लंबित हैं, "
            f"₹{snapshot['spent_this_week']:,.2f} खर्च (₹{snapshot['remaining_budget']:,.2f} बजट शेष), "
            f"नकद बैलेंस ₹{snapshot['cash_balance']:,.2f}।"
        )
    if lang == "mr":
        return (
            f"थेट खाते स्थिती: {snapshot['processed_records']} पावत्या तपासल्या, "
            f"{snapshot['pending_owner_approval']} मालकाच्या मंजुरीसाठी प्रलंबित आहेत, "
            f"₹{snapshot['spent_this_week']:,.2f} खर्च (₹{snapshot['remaining_budget']:,.2f} बजेट शिल्लक), "
            f"रोख शिल्लक ₹{snapshot['cash_balance']:,.2f}."
        )
    return (
        f"Live ledger: {snapshot['processed_records']} processed, "
        f"{snapshot['pending_owner_approval']} pending HITL approval, "
        f"₹{snapshot['spent_this_week']:,.2f} spent (₹{snapshot['remaining_budget']:,.2f} budget remaining), "
        f"cash balance ₹{snapshot['cash_balance']:,.2f}."
    )


_INDIC_INVOICE_KEYWORDS = (
    "बिल",
    "पावती",
    "बैच",
    "इनवॉइस",
    "सप्ताह",
    "हफ्ता",
    "आठवडा",
    "धोखाधड़ी",
    "फसवणूक",
    "डुप्लिकेट",
    "लंबित",
    "प्रलंबित",
)
_INDIC_LEDGER_KEYWORDS = (
    "बजट",
    "नकद",
    "रोकड़",
    "रोख",
    "बैलेंस",
    "शिल्लक",
    "स्थिति",
    "स्टेटस",
    "सारांश",
    "कितना",
    "किती",
)


def _format_invoice_finding(item: dict[str, Any], lang: LanguageCode) -> str:
    prefix = f"{item['invoice_id']} ({item['language'].upper()} {item['format']}):"
    if lang == "hi":
        return (
            f"{prefix} PO {item['po_id']}, सप्लायर {item['supplier_id']}, ₹{item['amount']:,.2f}, "
            f"अपेक्षित निर्णय `{item.get('expected_outcome')}`।"
        )
    if lang == "mr":
        return (
            f"{prefix} PO {item['po_id']}, पुरवठादार {item['supplier_id']}, ₹{item['amount']:,.2f}, "
            f"अपेक्षित निर्णय `{item.get('expected_outcome')}`."
        )
    return (
        f"{prefix} PO {item['po_id']}, supplier {item['supplier_id']}, ₹{item['amount']:,.2f}, "
        f"expected gate `{item.get('expected_outcome')}`."
    )


def _append_supplier_findings(
    message: str,
    reply_lang: LanguageCode,
    tool_calls: list[ChatToolCall],
    findings: list[str],
) -> None:
    for sup_id in dict.fromkeys(re.findall(r"\bSUP-\d{3}\b", message.upper())):
        res = lookup_supplier_master(sup_id)
        tool_calls.append(
            ChatToolCall(name="lookup_supplier_master", args={"supplier_id": sup_id}, result=res)
        )
        if res.get("status") == "success":
            findings.append(_format_supplier_finding(res["supplier"], reply_lang))
        else:
            findings.append(res.get("message", f"Supplier {sup_id} lookup failed."))


def _append_po_findings(
    message: str,
    reply_lang: LanguageCode,
    tool_calls: list[ChatToolCall],
    findings: list[str],
) -> None:
    for po_id in dict.fromkeys(re.findall(r"\bPO-\d{4}-\d{3}\b", message.upper())):
        res = lookup_purchase_order(po_id)
        tool_calls.append(
            ChatToolCall(name="lookup_purchase_order", args={"po_id": po_id}, result=res)
        )
        if res.get("status") == "success":
            findings.append(_format_po_finding(res["purchase_order"], reply_lang))
        else:
            findings.append(res.get("message", f"PO {po_id} lookup failed."))


def _append_invoice_findings(
    message: str,
    lower: str,
    reply_lang: LanguageCode,
    inv_matches: list[str],
    tool_calls: list[ChatToolCall],
    findings: list[str],
) -> list[dict[str, Any]] | None:
    should_list = (
        bool(inv_matches)
        or bool(re.search(r"\b(batch|invoice|invoices|week|week-1|fraud|quarantine|pending|all)\b", lower))
        or any(k in message for k in _INDIC_INVOICE_KEYWORDS)
    )
    if not should_list:
        return None

    inv_res = list_week1_invoices_tool()
    tool_calls.append(ChatToolCall(name="list_week1_invoices_tool", args={}, result=inv_res))
    invoices_cache = inv_res["invoices"] if inv_res.get("status") == "success" else None

    if inv_matches and invoices_cache is not None:
        for inv_id in inv_matches:
            for item in invoices_cache:
                if item["invoice_id"] == inv_id:
                    findings.append(_format_invoice_finding(item, reply_lang))
    elif not findings:
        count = inv_res.get("count", 0)
        if reply_lang == "hi":
            findings.append(f"HI/MR/EN में {count} सिंथेटिक साप्ताहिक बिल लोड किए गए हैं।")
        elif reply_lang == "mr":
            findings.append(f"HI/MR/EN मधील {count} सिंथेटिक साप्ताहिक पावत्या लोड केल्या आहेत.")
        else:
            findings.append(f"Loaded {count} synthetic week-1 invoices across HI/MR/EN.")

    return invoices_cache


def _append_translation_finding(
    message: str,
    lower: str,
    inv_matches: list[str],
    week1_invoices_cache: list[dict[str, Any]] | None,
    tool_calls: list[ChatToolCall],
    findings: list[str],
) -> None:
    translate_requested = bool(
        re.search(r"\b(hindi|marathi|translate|hi|mr|bhashini)\b", lower)
        or any(k in message for k in ("हिंदी", "हिन्दी", "मराठी", "अनुवाद", "भाषांतर"))
    )
    if not translate_requested:
        return

    lang: LanguageCode = "mr" if ("मराठी" in message or re.search(r"\b(marathi|mr)\b", lower)) else "hi"
    if week1_invoices_cache is None:
        inv_res = list_week1_invoices_tool()
        if inv_res.get("status") == "success":
            week1_invoices_cache = inv_res["invoices"]

    target_inv = None
    if week1_invoices_cache:
        if inv_matches:
            target_inv = next(
                (i for i in week1_invoices_cache if i["invoice_id"] == inv_matches[0]),
                None,
            )
        if target_inv is None:
            target_inv = next(
                (i for i in week1_invoices_cache if i.get("expected_outcome") == "QUARANTINE_BANK_CHANGE"),
                week1_invoices_cache[0],
            )

    alert_invoice_id = target_inv["invoice_id"] if target_inv else "INV-9004"
    alert_action = (
        str(target_inv.get("expected_outcome") or "QUARANTINE_BANK_CHANGE")
        if target_inv
        else "QUARANTINE_BANK_CHANGE"
    )
    alert_amount = float(target_inv["amount"]) if target_inv else 6200.0
    alert_supplier_name = "Navrang Spices & Pulses"
    if target_inv:
        sup_lookup = lookup_supplier_master(target_inv["supplier_id"])
        if sup_lookup.get("status") == "success":
            alert_supplier_name = sup_lookup["supplier"]["name"]

    loc_res = localize_payment_alert(
        target_language=lang,
        action=alert_action,
        invoice_id=alert_invoice_id,
        supplier_name=alert_supplier_name,
        amount=alert_amount,
    )
    tool_calls.append(
        ChatToolCall(
            name="localize_payment_alert",
            args={
                "target_language": lang,
                "action": alert_action,
                "invoice_id": alert_invoice_id,
                "supplier_name": alert_supplier_name,
                "amount": alert_amount,
            },
            result=loc_res,
        )
    )
    if loc_res.get("status") == "success":
        findings.append(f"Localized alert ({lang.upper()}): {loc_res['localized_text']}")


def _append_ledger_finding(
    message: str,
    lower: str,
    reply_lang: LanguageCode,
    live_context: dict[str, Any],
    tool_calls: list[ChatToolCall],
    findings: list[str],
) -> None:
    if not (
        not tool_calls
        or any(k in lower for k in ("budget", "cash", "status", "summary", "ledger", "metric"))
        or any(k in message for k in _INDIC_LEDGER_KEYWORDS)
    ):
        return

    snapshot = {
        "status": "success",
        "processed_records": live_context.get("processed_records", 0),
        "pending_owner_approval": live_context.get("pending_owner_approval", 0),
        "spent_this_week": live_context.get("spent_this_week", 0.0),
        "remaining_budget": live_context.get("remaining_budget", 15000.0),
        "cash_balance": live_context.get("cash_balance", 20000.0),
    }
    tool_calls.append(ChatToolCall(name="get_ledger_snapshot", args={}, result=snapshot))
    findings.append(_format_ledger_finding(snapshot, reply_lang))


def _run_deterministic_assistant_tools(
    *,
    message: str,
    live_context: dict[str, Any],
) -> tuple[str, list[ChatToolCall]]:
    """Execute real ADK tool functions locally across EN/HI/MR when Gemini credentials are offline."""
    tool_calls: list[ChatToolCall] = []
    findings: list[str] = []
    lower = message.lower()
    reply_lang = _detect_chat_language(message)
    inv_matches = list(dict.fromkeys(re.findall(r"\bINV-\d{4}\b", message.upper())))

    _append_supplier_findings(message, reply_lang, tool_calls, findings)
    _append_po_findings(message, reply_lang, tool_calls, findings)
    week1_cache = _append_invoice_findings(
        message, lower, reply_lang, inv_matches, tool_calls, findings
    )
    _append_translation_finding(
        message, lower, inv_matches, week1_cache, tool_calls, findings
    )
    _append_ledger_finding(message, lower, reply_lang, live_context, tool_calls, findings)

    return " ".join(findings), tool_calls


def _run_coro_sync(coro: Any) -> Any:
    """Execute an async coroutine safely whether or not an event loop is running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


workflow_service = WorkflowRunnerService()
