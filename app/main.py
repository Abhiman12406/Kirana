"""FastAPI backend for KiranaPay Guard (RP-1)."""

from __future__ import annotations

import csv
import hmac
import io
import logging
import time
import uuid
from collections import defaultdict, deque
from threading import Lock
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.agent import (
    MODEL_NAME,
    build_workflow_topology,
    has_llm_credentials,
    root_agent,
)
from app.bhashini import (
    VoiceSynthesizeRequest,
    VoiceSynthesizeResponse,
    VoiceTranscribeRequest,
    VoiceTranscribeResponse,
    VoiceTranslateRequest,
    VoiceTranslateResponse,
    synthesize_speech,
    transcribe_speech,
    translate_alert,
)
from app.db import MetricsSummary, PaymentLogEntry, ProcessedInvoiceRecord, store
from app.invoice_parser import ParsedInvoiceExtraction, parse_invoice_document
from app.models import Invoice, InvoiceFormat, PurchaseOrder, Supplier
from app.security import (
    get_allowed_cors_origin_regex,
    get_allowed_cors_origins,
    is_production_env,
    require_api_auth,
    sanitize_csv_cell,
    verify_upload_magic_bytes,
)
from app.whatsapp import (
    WhatsAppOutboundMessage,
    WhatsAppSimulateRequest,
    WhatsAppWebhookResult,
    get_whatsapp_verify_token,
    is_whatsapp_configured,
    verify_webhook_signature,
    whatsapp_service,
)
from app.workflow_runner import AgentChatOutcome, workflow_service

logger = logging.getLogger(__name__)

app = FastAPI(
    title="KiranaPay Guard (RP-1)",
    description="Autonomous supplier payment assistant with 4-gate policy engine and sandbox execution.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_cors_origins(),
    allow_origin_regex=get_allowed_cors_origin_regex(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)

# Sliding-window per-client rate limiter (single-process; back with Redis for multi-instance).
_RATE_LIMIT_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_RATE_LIMIT_LOCK = Lock()
_RATE_LIMIT_WINDOW_SECONDS = 60.0
_RATE_LIMIT_MAX_REQUESTS = 120


def rate_limit_guard(request: Request) -> None:
    """Enforce a per-client sliding-window rate limit (120 req/min)."""
    client_ip = request.client.host if request.client else "unknown"
    key = f"{client_ip}:{request.url.path}"
    now = time.monotonic()
    with _RATE_LIMIT_LOCK:
        cutoff = now - _RATE_LIMIT_WINDOW_SECONDS
        if len(_RATE_LIMIT_BUCKETS) > 10_000:
            stale_keys = [k for k, q in _RATE_LIMIT_BUCKETS.items() if not q or q[-1] < cutoff]
            for k in stale_keys:
                del _RATE_LIMIT_BUCKETS[k]
        bucket = _RATE_LIMIT_BUCKETS[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= _RATE_LIMIT_MAX_REQUESTS:
            raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")
        bucket.append(now)


@app.middleware("http")
async def add_security_headers(request: Request, call_next: Any) -> Response:
    """Attach standard security headers to every HTTP response."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'"
    if is_production_env():
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


class RunWeekRequest(BaseModel):
    """Optional configuration overrides for running the 1-week synthetic demo."""

    weekly_budget_cap: float = Field(default=15000.0, gt=0)
    cash_balance: float = Field(default=20000.0, ge=0)
    cash_safety_threshold: float = Field(default=5000.0, ge=0)
    hold_on_cash_floor: bool = False


class RunWeekResponse(BaseModel):
    """Response from running the 1-week batch."""

    records: list[ProcessedInvoiceRecord]
    metrics: MetricsSummary
    logs: list[PaymentLogEntry]


class OwnerDecisionRequest(BaseModel):
    """Owner approval or rejection payload."""

    approved: bool
    note: str | None = Field(default=None, max_length=500)


class EvaluateInvoiceResponse(BaseModel):
    """Response from submitting a live ad-hoc invoice through the ADK workflow."""

    record: ProcessedInvoiceRecord
    metrics: MetricsSummary
    logs: list[PaymentLogEntry]


class AgentChatRequest(BaseModel):
    """Shop-owner natural-language query routed through the assistant agent."""

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")


class TopologyNodeInfo(BaseModel):
    """Metadata for a node in the KiranaPay Guard ADK workflow graph."""

    id: str
    label: str
    kind: str
    description: str


class TopologyEdgeInfo(BaseModel):
    """Directed edge in the ADK workflow graph."""

    source: str
    target: str
    condition: str | None = None


class AgentTopologyResponse(BaseModel):
    """Live introspected ADK workflow graph and tool registry."""

    workflow_name: str
    description: str
    resumable: bool
    model: str
    llm_configured: bool
    nodes: list[TopologyNodeInfo]
    edges: list[TopologyEdgeInfo]
    assistant_tools: list[str]


@app.get("/")
def root_status() -> dict[str, str]:
    """Lightweight root status endpoint for platform probes and quick browser checks."""
    return {
        "status": "ok",
        "service": "kiranapay-guard",
        "health": "/api/health",
    }


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    """Health check endpoint."""
    return {
        "status": "ok",
        "service": "kiranapay-guard",
        "workflow": root_agent.name,
        "model": MODEL_NAME,
        "llm_configured": has_llm_credentials(),
        "resumable": True,
        "mode": "supabase" if store._supabase is not None else "local_fallback",
        "whatsapp_configured": is_whatsapp_configured(),
    }


@app.get("/api/suppliers", response_model=list[Supplier], dependencies=[Depends(require_api_auth)])
def list_suppliers() -> list[Supplier]:
    """Return the read-only verified supplier master."""
    return list(store.suppliers.values())


@app.get("/api/purchase-orders", response_model=list[PurchaseOrder], dependencies=[Depends(require_api_auth)])
def list_purchase_orders() -> list[PurchaseOrder]:
    """Return the purchase order ledger used for 2-way invoice matching."""
    return list(store.purchase_orders.values())


@app.post(
    "/api/run-week",
    response_model=RunWeekResponse,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
async def run_week(payload: RunWeekRequest | None = None) -> RunWeekResponse:
    """Process the 1-week synthetic invoice batch through the 4-gate policy engine."""
    req = payload or RunWeekRequest()
    records = await store.run_week_batch_async(
        weekly_budget_cap=req.weekly_budget_cap,
        cash_balance=req.cash_balance,
        cash_safety_threshold=req.cash_safety_threshold,
        hold_on_cash_floor=req.hold_on_cash_floor,
    )
    return RunWeekResponse(
        records=records,
        metrics=store.compute_metrics(),
        logs=store.logs,
    )


@app.get("/api/invoices", response_model=list[ProcessedInvoiceRecord], dependencies=[Depends(require_api_auth)])
def list_invoices(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ProcessedInvoiceRecord]:
    """List processed invoices from the current run with bounded pagination."""
    return store.records[offset : offset + limit]


_MAX_PARSE_UPLOAD_BYTES = 5 * 1024 * 1024
_ALLOWED_PARSE_MIME_PREFIXES = ("image/",)
_ALLOWED_PARSE_MIME_EXACT = {
    "application/pdf",
    "application/json",
    "text/plain",
    "text/csv",
}
_ALLOWED_PARSE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".txt", ".json"}


@app.post(
    "/api/invoices/parse",
    response_model=ParsedInvoiceExtraction,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
async def parse_invoice_endpoint(
    file: UploadFile | None = File(default=None),
    raw_text: str = Form(default="", max_length=20_000),
    format: InvoiceFormat | None = Form(default=None),
) -> ParsedInvoiceExtraction:
    """Extract structured invoice fields from raw HI/MR/EN text or an uploaded scan/photo."""
    file_bytes: bytes | None = None
    filename: str | None = None
    mime_type: str | None = None

    if file is not None:
        filename = file.filename or "upload"
        mime_type = (file.content_type or "").lower() or None
        ext = f".{filename.rsplit('.', 1)[-1].lower()}" if "." in filename else ""
        mime_ok = (
            mime_type is None
            or mime_type.startswith(_ALLOWED_PARSE_MIME_PREFIXES)
            or mime_type in _ALLOWED_PARSE_MIME_EXACT
        )
        if not mime_ok or (ext and ext not in _ALLOWED_PARSE_EXTENSIONS):
            raise HTTPException(
                status_code=400,
                detail="Unsupported file type. Upload a PNG/JPG/WEBP photo, PDF scan, or TXT/JSON invoice.",
            )
        file_bytes = await file.read(_MAX_PARSE_UPLOAD_BYTES + 1)
        if len(file_bytes) > _MAX_PARSE_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Uploaded invoice exceeds the 5 MB limit.")
        if not verify_upload_magic_bytes(file_bytes, ext=ext, mime_type=mime_type):
            raise HTTPException(
                status_code=400,
                detail="Uploaded file content does not match the declared file type.",
            )

    if not raw_text.strip() and not file_bytes:
        raise HTTPException(
            status_code=400,
            detail="Provide either 'raw_text' or an uploaded invoice scan/photo.",
        )

    return parse_invoice_document(
        raw_text=raw_text,
        file_bytes=file_bytes,
        filename=filename,
        mime_type=mime_type,
        invoice_format=format,
    )


@app.post(
    "/api/invoices/evaluate",
    response_model=EvaluateInvoiceResponse,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
async def evaluate_single_invoice(invoice: Invoice) -> EvaluateInvoiceResponse:
    """Evaluate a live ad-hoc invoice through the ADK Workflow against the active ledger."""
    record = await store.evaluate_single_invoice_async(invoice)
    return EvaluateInvoiceResponse(
        record=record,
        metrics=store.compute_metrics(),
        logs=store.logs,
    )


@app.post(
    "/api/invoices/{invoice_id}/decision",
    response_model=ProcessedInvoiceRecord,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
async def decide_invoice(invoice_id: str, payload: OwnerDecisionRequest) -> ProcessedInvoiceRecord:
    """Approve or reject a held, flagged, or quarantined invoice."""
    try:
        return await store.apply_owner_decision_async(
            invoice_id,
            approved=payload.approved,
            note=payload.note,
        )
    except KeyError as exc:
        logger.warning("Decision lookup failed for invoice %s: %s", invoice_id, exc)
        raise HTTPException(status_code=404, detail="Invoice not found.") from exc
    except ValueError as exc:
        logger.warning("Invalid decision request for invoice %s: %s", invoice_id, exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/logs", response_model=list[PaymentLogEntry], dependencies=[Depends(require_api_auth)])
def list_logs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[PaymentLogEntry]:
    """Return the plain-language payment and policy audit log with bounded pagination."""
    return store.logs[offset : offset + limit]


@app.get("/api/logs/export", dependencies=[Depends(require_api_auth)])
def export_logs_csv() -> Response:
    """Export the plain-language audit log as a downloadable CSV file."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "invoice_id",
            "supplier_id",
            "action",
            "amount_inr",
            "payment_mode",
            "transaction_id",
            "language",
            "plain_language_message",
        ]
    )
    for entry in store.logs:
        writer.writerow(
            [
                entry.id,
                entry.created_at,
                sanitize_csv_cell(entry.invoice_id),
                sanitize_csv_cell(entry.supplier_id),
                sanitize_csv_cell(entry.action),
                f"{entry.amount:.2f}",
                sanitize_csv_cell(entry.payment_mode or ""),
                sanitize_csv_cell(entry.transaction_id or ""),
                sanitize_csv_cell(entry.language),
                sanitize_csv_cell(entry.plain_language_message),
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="kiranapay_audit_log.csv"'},
    )


@app.get("/api/metrics", response_model=MetricsSummary, dependencies=[Depends(require_api_auth)])
def get_metrics() -> MetricsSummary:
    """Return accuracy, rule compliance, and fraud-caught metrics vs. manual baseline."""
    return store.compute_metrics()


@app.post(
    "/api/voice/translate",
    response_model=VoiceTranslateResponse,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
def voice_translate(payload: VoiceTranslateRequest) -> VoiceTranslateResponse:
    """Translate or localize a plain-language alert into Hindi, Marathi, or English."""
    try:
        return translate_alert(payload)
    except ValueError as exc:
        logger.warning("Voice translate error: %s", exc)
        raise HTTPException(status_code=400, detail="Invalid translation request.") from exc


@app.post(
    "/api/voice/speak",
    response_model=VoiceSynthesizeResponse,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
def voice_speak(payload: VoiceSynthesizeRequest) -> VoiceSynthesizeResponse:
    """Synthesize Hindi, Marathi, or English voiceover audio via Bhashini TTS."""
    try:
        return synthesize_speech(payload)
    except ValueError as exc:
        logger.warning("Voice speak error: %s", exc)
        raise HTTPException(status_code=400, detail="Invalid speech synthesis request.") from exc


@app.post(
    "/api/voice/transcribe",
    response_model=VoiceTranscribeResponse,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
def voice_transcribe(payload: VoiceTranscribeRequest) -> VoiceTranscribeResponse:
    """Transcribe Hindi, Marathi, or English audio via Bhashini ASR."""
    try:
        return transcribe_speech(payload)
    except ValueError as exc:
        logger.warning("Voice transcribe error: %s", exc)
        raise HTTPException(status_code=400, detail="Invalid transcription request.") from exc


@app.get("/api/agent/topology", response_model=AgentTopologyResponse, dependencies=[Depends(require_api_auth)])
def get_agent_topology() -> AgentTopologyResponse:
    """Return the live ADK graph workflow topology, nodes, edges, and registered tools."""
    return AgentTopologyResponse(**build_workflow_topology())


@app.post(
    "/api/agent/chat",
    response_model=AgentChatOutcome,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
async def agent_chat(payload: AgentChatRequest) -> AgentChatOutcome:
    """Query the KiranaPay assistant branch with live ledger state context."""
    metrics = store.compute_metrics()
    session_id = payload.session_id or f"chat-{uuid.uuid4().hex[:8]}"
    return await workflow_service.run_chat(
        message=payload.message,
        session_id=session_id,
        live_context={
            "processed_records": metrics.total_invoices,
            "pending_owner_approval": metrics.pending_owner_approval,
            "spent_this_week": metrics.spent_this_week,
            "remaining_budget": metrics.remaining_budget,
            "cash_balance": metrics.cash_balance,
        },
    )


@app.get("/api/whatsapp/status", dependencies=[Depends(require_api_auth)])
def whatsapp_status() -> dict[str, Any]:
    """Return WhatsApp Business Cloud API configuration status and outbox count."""
    configured = is_whatsapp_configured()
    return {
        "configured": configured,
        "mode": "whatsapp_cloud_api" if configured else "local_simulator",
        "outbox_count": len(whatsapp_service.outbox),
    }


@app.get("/api/whatsapp/webhook", dependencies=[Depends(rate_limit_guard)])
def whatsapp_verify_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> PlainTextResponse:
    """Meta WhatsApp Cloud API webhook verification handshake."""
    expected_token = get_whatsapp_verify_token()
    if (
        hub_mode == "subscribe"
        and expected_token
        and hub_verify_token
        and hmac.compare_digest(hub_verify_token, expected_token)
    ):
        return PlainTextResponse(content=hub_challenge or "", status_code=200)
    raise HTTPException(status_code=403, detail="Invalid WhatsApp webhook verify token.")


@app.post("/api/whatsapp/webhook", response_model=WhatsAppWebhookResult, dependencies=[Depends(rate_limit_guard)])
async def whatsapp_receive_webhook(request: Request) -> WhatsAppWebhookResult:
    """Receive inbound WhatsApp Cloud API messages, media, voice notes, and button replies."""
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_webhook_signature(raw_body, signature):
        raise HTTPException(status_code=403, detail="Invalid WhatsApp webhook signature.")

    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.") from exc

    return await whatsapp_service.process_webhook_payload(payload)


@app.get("/api/whatsapp/outbox", response_model=list[WhatsAppOutboundMessage], dependencies=[Depends(require_api_auth)])
def whatsapp_list_outbox(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[WhatsAppOutboundMessage]:
    """Return recent outbound WhatsApp messages with bounded pagination."""
    return whatsapp_service.outbox[offset : offset + limit]


@app.delete("/api/whatsapp/outbox", dependencies=[Depends(require_api_auth)])
def whatsapp_clear_outbox() -> dict[str, str]:
    """Clear the local WhatsApp outbound message log."""
    whatsapp_service.clear_outbox()
    return {"status": "cleared"}


@app.post(
    "/api/whatsapp/simulate",
    response_model=WhatsAppWebhookResult,
    dependencies=[Depends(require_api_auth), Depends(rate_limit_guard)],
)
async def whatsapp_simulate(payload: WhatsAppSimulateRequest) -> WhatsAppWebhookResult:
    """Simulate an inbound WhatsApp message (text, photo, voice note, or button tap) locally."""
    if is_production_env():
        raise HTTPException(status_code=403, detail="WhatsApp simulator is disabled in production.")
    return await whatsapp_service.simulate_inbound(payload)
