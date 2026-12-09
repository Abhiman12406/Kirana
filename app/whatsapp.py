"""WhatsApp Business Cloud API integration for KiranaPay Guard (RP-1).

Supports:
- Meta webhook verification (GET) and optional HMAC-SHA256 signature validation (POST)
- Inbound text, image/document scans, voice notes (audio), and interactive button replies
- Outbound Voice-Narrated Pre-Pay Verification Cards (Bhashini TTS + 2-button reply card)
- Deterministic local_simulator outbox fallback when Meta Cloud API credentials are unset
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import re
import urllib.error
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.bhashini import (
    VoiceSynthesizeRequest,
    VoiceTranscribeRequest,
    synthesize_speech,
    transcribe_speech,
)
from app.db import ProcessedInvoiceRecord, store
from app.invoice_parser import ParsedInvoiceExtraction, parse_invoice_document
from app.models import Invoice, InvoiceFormat, LanguageCode
from app.whatsapp_client import (
    DEFAULT_GRAPH_VERSION,
    DEFAULT_VERIFY_TOKEN,
    MAX_WHATSAPP_MEDIA_BYTES,
    build_interactive_prepay_payload,
    build_text_payload,
    decode_base64_bounded as _decode_base64_bounded,
    get_owner_whatsapp_numbers,
    get_whatsapp_access_token,
    get_whatsapp_app_secret,
    get_whatsapp_graph_version,
    get_whatsapp_phone_number_id,
    get_whatsapp_verify_token,
    graph_download_media as _graph_download_media,
    graph_post_json as _graph_post_json,
    graph_upload_media as _graph_upload_media,
    is_authorized_owner_sender,
    is_whatsapp_configured,
    verify_webhook_signature,
)
from app.workflow_runner import workflow_service

_INVOICE_ID_RE = re.compile(r"\b(INV[-_]?\d{3,8}|WA[-_][A-Z0-9]{4,10})\b", re.IGNORECASE)
_APPROVE_KEYWORDS = (
    "approve",
    "approved",
    "pay",
    "yes",
    "haan",
    "han",
    "ha",
    "bhej do",
    "kar do",
    "ok",
    "okay",
    "हाँ",
    "हां",
    "होय",
    "मंजूर",
    "पाठवा",
)
_REJECT_KEYWORDS = (
    "reject",
    "rejected",
    "roko",
    "rok",
    "stop",
    "hold",
    "no",
    "nahi",
    "na",
    "cancel",
    "रोको",
    "नहीं",
    "नको",
    "नाही",
    "रद्द",
)


class WhatsAppOutboundMessage(BaseModel):
    """Recorded outbound WhatsApp message (live Graph API or local simulator)."""

    id: str
    to: str
    message_type: Literal["text", "interactive", "audio"]
    payload: dict[str, Any]
    provider: Literal["whatsapp_cloud_api", "local_simulator"]
    delivered: bool
    graph_message_id: str | None = None
    error: str | None = None
    created_at: str
    invoice_id: str | None = None
    spoken_text: str | None = None
    audio_base64: str | None = None


class WhatsAppSimulateRequest(BaseModel):
    """Developer/demo payload to simulate an inbound WhatsApp message locally."""

    from_number: str = Field(default="+919820012345", min_length=3, max_length=32)
    text: str | None = None
    button_id: str | None = None
    button_title: str | None = None
    image_base64: str | None = None
    document_base64: str | None = None
    audio_base64: str | None = None
    mock_transcript: str | None = None
    mime_type: str | None = None
    filename: str | None = None
    caption: str | None = None


class WhatsAppWebhookResult(BaseModel):
    """Summary returned after processing a WhatsApp Cloud API webhook payload."""

    status: str = "ok"
    mode: Literal["whatsapp_cloud_api", "local_simulator"]
    processed_messages: int
    events: list[dict[str, Any]] = Field(default_factory=list)
    outbound_messages: list[WhatsAppOutboundMessage] = Field(default_factory=list)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_decision_intent(text: str) -> tuple[bool | None, str | None]:
    """Detect approve/reject intent and optional invoice ID from a text or voice transcript."""
    cleaned = text.strip()
    if not cleaned:
        return None, None

    inv_match = _INVOICE_ID_RE.search(cleaned)
    invoice_id = inv_match.group(1).upper().replace("_", "-") if inv_match else None

    lowered = cleaned.lower()
    tokens = set(re.findall(r"[\w\u0900-\u097F]+", lowered))

    # Avoid misclassifying full invoice texts as decisions
    if len(cleaned) > 120 and ("₹" in cleaned or "po-" in lowered or "inv-" in lowered):
        return None, invoice_id

    approve_hit = any(kw in tokens or (len(kw.split()) > 1 and kw in lowered) for kw in _APPROVE_KEYWORDS)
    reject_hit = any(kw in tokens or (len(kw.split()) > 1 and kw in lowered) for kw in _REJECT_KEYWORDS)

    if approve_hit and not reject_hit:
        return True, invoice_id
    if reject_hit and not approve_hit:
        return False, invoice_id
    return None, invoice_id


def _find_pending_invoice_id(explicit_invoice_id: str | None) -> str | None:
    if explicit_invoice_id:
        rec = store.find_record(explicit_invoice_id)
        if rec and rec.status == "pending_approval":
            return rec.invoice.invoice_id
        return explicit_invoice_id
    for rec in reversed(store.records):
        if rec.status == "pending_approval":
            return rec.invoice.invoice_id
    return None


def _looks_like_invoice(parsed: ParsedInvoiceExtraction) -> bool:
    return any(
        value is not None
        for value in (
            parsed.amount,
            parsed.invoice_id,
            parsed.po_id,
            parsed.supplier_id,
            parsed.bank_account,
        )
    )


def _build_invoice_from_extraction(
    parsed: ParsedInvoiceExtraction,
    *,
    fallback_text: str,
    invoice_format: InvoiceFormat,
    content_bytes: bytes | None = None,
) -> Invoice:
    content_hash = hashlib.sha256(content_bytes).hexdigest()[:16] if content_bytes else None
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Invoice(
        invoice_id=parsed.invoice_id or f"WA-{uuid.uuid4().hex[:6].upper()}",
        po_id=parsed.po_id or "PO-UNKNOWN",
        supplier_id=parsed.supplier_id or "SUP-UNKNOWN",
        language=parsed.language,
        format=parsed.format or invoice_format,
        raw_text=parsed.raw_text or fallback_text,
        amount=parsed.amount if parsed.amount is not None else 0.0,
        bank_account=parsed.bank_account or "",
        date=parsed.date or today_iso,
        content_hash=content_hash,
    )


class WhatsAppService:
    """Handles inbound WhatsApp webhook events and outbound Cloud API / simulator dispatch."""

    def __init__(self, max_outbox: int = 100) -> None:
        self._outbox: list[WhatsAppOutboundMessage] = []
        self._max_outbox = max_outbox

    @property
    def outbox(self) -> list[WhatsAppOutboundMessage]:
        return list(self._outbox)

    def clear_outbox(self) -> None:
        self._outbox.clear()

    def _record_outbound(self, msg: WhatsAppOutboundMessage) -> WhatsAppOutboundMessage:
        self._outbox.append(msg)
        if len(self._outbox) > self._max_outbox:
            self._outbox = self._outbox[-self._max_outbox :]
        return msg

    def send_text(
        self,
        to: str,
        body_text: str,
        *,
        invoice_id: str | None = None,
    ) -> WhatsAppOutboundMessage:
        payload = build_text_payload(to, body_text)
        return self._dispatch_payload(
            to=to,
            message_type="text",
            payload=payload,
            invoice_id=invoice_id,
        )

    def send_interactive_card(
        self,
        to: str,
        record: ProcessedInvoiceRecord,
        localized_text: str,
    ) -> WhatsAppOutboundMessage:
        payload = build_interactive_prepay_payload(to, record, localized_text)
        return self._dispatch_payload(
            to=to,
            message_type="interactive",
            payload=payload,
            invoice_id=record.invoice.invoice_id,
            spoken_text=localized_text,
        )

    def send_voice_note(
        self,
        to: str,
        *,
        spoken_text: str,
        language: LanguageCode,
        invoice_id: str | None = None,
    ) -> WhatsAppOutboundMessage:
        tts = synthesize_speech(
            VoiceSynthesizeRequest(text=spoken_text, target_language=language)
        )
        phone_id = get_whatsapp_phone_number_id()
        live = is_whatsapp_configured()

        if live and tts.audio_base64:
            try:
                audio_bytes = base64.b64decode(tts.audio_base64)
                media_id = _graph_upload_media(audio_bytes, tts.mime_type, "alert.wav")
                if media_id:
                    payload = {
                        "messaging_product": "whatsapp",
                        "recipient_type": "individual",
                        "to": to,
                        "type": "audio",
                        "audio": {"id": media_id},
                    }
                    resp = _graph_post_json(f"{phone_id}/messages", payload)
                    msg_id = (resp.get("messages") or [{}])[0].get("id")
                    return self._record_outbound(
                        WhatsAppOutboundMessage(
                            id=f"wa-out-{uuid.uuid4().hex[:8]}",
                            to=to,
                            message_type="audio",
                            payload=payload,
                            provider="whatsapp_cloud_api",
                            delivered=True,
                            graph_message_id=msg_id,
                            created_at=_now_iso(),
                            invoice_id=invoice_id,
                            spoken_text=spoken_text,
                            audio_base64=tts.audio_base64,
                        )
                    )
            except Exception as exc:
                return self._record_outbound(
                    WhatsAppOutboundMessage(
                        id=f"wa-out-{uuid.uuid4().hex[:8]}",
                        to=to,
                        message_type="audio",
                        payload={"type": "audio", "spoken_text": spoken_text, "language": language},
                        provider="whatsapp_cloud_api",
                        delivered=False,
                        error=str(exc),
                        created_at=_now_iso(),
                        invoice_id=invoice_id,
                        spoken_text=spoken_text,
                        audio_base64=tts.audio_base64,
                    )
                )

        # Local simulator / browser_fallback audio note record
        return self._record_outbound(
            WhatsAppOutboundMessage(
                id=f"wa-out-{uuid.uuid4().hex[:8]}",
                to=to,
                message_type="audio",
                payload={
                    "messaging_product": "whatsapp",
                    "to": to,
                    "type": "audio",
                    "language": language,
                    "tts_provider": tts.provider,
                    "spoken_text": spoken_text,
                },
                provider="local_simulator",
                delivered=True,
                created_at=_now_iso(),
                invoice_id=invoice_id,
                spoken_text=spoken_text,
                audio_base64=tts.audio_base64,
            )
        )

    def _dispatch_payload(
        self,
        *,
        to: str,
        message_type: Literal["text", "interactive", "audio"],
        payload: dict[str, Any],
        invoice_id: str | None = None,
        spoken_text: str | None = None,
    ) -> WhatsAppOutboundMessage:
        if is_whatsapp_configured():
            phone_id = get_whatsapp_phone_number_id()
            try:
                resp = _graph_post_json(f"{phone_id}/messages", payload)
                msg_id = (resp.get("messages") or [{}])[0].get("id")
                return self._record_outbound(
                    WhatsAppOutboundMessage(
                        id=f"wa-out-{uuid.uuid4().hex[:8]}",
                        to=to,
                        message_type=message_type,
                        payload=payload,
                        provider="whatsapp_cloud_api",
                        delivered=True,
                        graph_message_id=msg_id,
                        created_at=_now_iso(),
                        invoice_id=invoice_id,
                        spoken_text=spoken_text,
                    )
                )
            except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as exc:
                return self._record_outbound(
                    WhatsAppOutboundMessage(
                        id=f"wa-out-{uuid.uuid4().hex[:8]}",
                        to=to,
                        message_type=message_type,
                        payload=payload,
                        provider="whatsapp_cloud_api",
                        delivered=False,
                        error=str(exc),
                        created_at=_now_iso(),
                        invoice_id=invoice_id,
                        spoken_text=spoken_text,
                    )
                )

        return self._record_outbound(
            WhatsAppOutboundMessage(
                id=f"wa-out-{uuid.uuid4().hex[:8]}",
                to=to,
                message_type=message_type,
                payload=payload,
                provider="local_simulator",
                delivered=True,
                created_at=_now_iso(),
                invoice_id=invoice_id,
                spoken_text=spoken_text,
            )
        )

    def _dispatch_invoice_outcome(
        self,
        to: str,
        record: ProcessedInvoiceRecord,
    ) -> list[WhatsAppOutboundMessage]:
        sent: list[WhatsAppOutboundMessage] = []
        localized = record.localized_message or record.decision.reason
        inv = record.invoice

        if record.decision.requires_owner_approval:
            sent.append(
                self.send_voice_note(
                    to,
                    spoken_text=localized,
                    language=inv.language,
                    invoice_id=inv.invoice_id,
                )
            )
            sent.append(self.send_interactive_card(to, record, localized))
            return sent

        if record.decision.action == "PAY" and record.payment_receipt is not None:
            receipt = record.payment_receipt
            msg = (
                f"✅ [TEST MODE] {localized}\n"
                f"Invoice: {inv.invoice_id} | Txn: {receipt.transaction_id} ({receipt.mode})"
            )
        else:
            msg = f"🛡️ [KiranaPay Guard] {localized}\nInvoice: {inv.invoice_id} | Action: {record.decision.action}"

        sent.append(self.send_text(to, msg, invoice_id=inv.invoice_id))
        return sent

    async def _handle_decision_action(
        self,
        *,
        sender: str,
        invoice_id: str,
        approved: bool,
        note: str,
    ) -> tuple[dict[str, Any], list[WhatsAppOutboundMessage]]:
        if not is_authorized_owner_sender(sender):
            outbound = [
                self.send_text(
                    sender,
                    "Unauthorized: only the registered shop owner can approve or reject payments.",
                    invoice_id=invoice_id,
                )
            ]
            return (
                {
                    "type": "unauthorized_decision_attempt",
                    "invoice_id": invoice_id,
                    "sender": sender,
                },
                outbound,
            )

        try:
            rec = await store.apply_owner_decision_async(
                invoice_id,
                approved=approved,
                note=note,
            )
            localized = rec.localized_message or (
                f"Approved {invoice_id}." if approved else f"Rejected {invoice_id}."
            )
            if approved and rec.payment_receipt is not None:
                reply_text = (
                    f"✅ [TEST MODE] {localized}\n"
                    f"Txn: {rec.payment_receipt.transaction_id} ({rec.payment_receipt.mode})"
                )
            else:
                reply_text = f"🛑 {localized}"
            outbound = [self.send_text(sender, reply_text, invoice_id=invoice_id)]
            return (
                {
                    "type": "owner_decision",
                    "invoice_id": invoice_id,
                    "approved": approved,
                    "status": rec.status,
                },
                outbound,
            )
        except KeyError:
            outbound = [self.send_text(sender, f"⚠️ Invoice {invoice_id} was not found.", invoice_id=invoice_id)]
            return (
                {
                    "type": "owner_decision_error",
                    "invoice_id": invoice_id,
                    "error": "not_found",
                },
                outbound,
            )
        except ValueError:
            outbound = [
                self.send_text(
                    sender,
                    f"⚠️ Cannot process decision for {invoice_id} in its current state.",
                    invoice_id=invoice_id,
                )
            ]
            return (
                {
                    "type": "owner_decision_error",
                    "invoice_id": invoice_id,
                    "error": "invalid_state",
                },
                outbound,
            )

    async def _handle_text_or_transcript(
        self,
        *,
        sender: str,
        text: str,
        source_kind: str,
    ) -> tuple[dict[str, Any], list[WhatsAppOutboundMessage]]:
        approved_intent, explicit_inv_id = _parse_decision_intent(text)
        if approved_intent is not None:
            target_id = _find_pending_invoice_id(explicit_inv_id)
            if target_id is not None:
                return await self._handle_decision_action(
                    sender=sender,
                    invoice_id=target_id,
                    approved=approved_intent,
                    note=f"WhatsApp {source_kind} from {sender}: {text}",
                )

        parsed = parse_invoice_document(raw_text=text, invoice_format="typed_text")
        if _looks_like_invoice(parsed):
            invoice = _build_invoice_from_extraction(
                parsed,
                fallback_text=text,
                invoice_format="typed_text",
                content_bytes=text.encode("utf-8"),
            )
            rec = await store.evaluate_single_invoice_async(invoice)
            outbound = self._dispatch_invoice_outcome(sender, rec)
            return (
                {
                    "type": "invoice_evaluated",
                    "invoice_id": rec.invoice.invoice_id,
                    "action": rec.decision.action,
                    "status": rec.status,
                },
                outbound,
            )

        metrics = store.compute_metrics()
        chat_outcome = await workflow_service.run_chat(
            message=text,
            session_id=f"wa-{sender}",
            live_context={
                "processed_records": metrics.total_invoices,
                "pending_owner_approval": metrics.pending_owner_approval,
                "spent_this_week": metrics.spent_this_week,
                "remaining_budget": metrics.remaining_budget,
                "cash_balance": metrics.cash_balance,
            },
        )
        outbound = [self.send_text(sender, chat_outcome.reply)]
        return (
            {
                "type": "assistant_chat",
                "provider": chat_outcome.provider,
                "reply": chat_outcome.reply,
            },
            outbound,
        )

    async def process_webhook_payload(
        self,
        payload: dict[str, Any],
        *,
        allow_mock_media: bool = False,
    ) -> WhatsAppWebhookResult:
        """Process a Meta WhatsApp Cloud API webhook JSON payload."""
        configured = is_whatsapp_configured()
        mode: Literal["whatsapp_cloud_api", "local_simulator"] = (
            "whatsapp_cloud_api" if configured else "local_simulator"
        )
        honor_mock = allow_mock_media or not configured
        events: list[dict[str, Any]] = []
        outbound_messages: list[WhatsAppOutboundMessage] = []
        processed = 0

        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value") or {}
                for msg in value.get("messages", []):
                    processed += 1
                    sender = str(msg.get("from") or "unknown")
                    msg_type = str(msg.get("type") or "text")

                    if msg_type == "interactive":
                        interactive = msg.get("interactive") or {}
                        btn = interactive.get("button_reply") or {}
                        btn_id = str(btn.get("id") or "")
                        if ":" in btn_id:
                            action_verb, invoice_id = btn_id.split(":", 1)
                            approved = action_verb.upper() == "APPROVE"
                            evt, out = await self._handle_decision_action(
                                sender=sender,
                                invoice_id=invoice_id,
                                approved=approved,
                                note=f"WhatsApp button '{btn.get('title', btn_id)}' by {sender}",
                            )
                            events.append(evt)
                            outbound_messages.extend(out)
                        else:
                            out = [self.send_text(sender, "Unrecognized button action.")]
                            events.append({"type": "ignored_interactive", "button_id": btn_id})
                            outbound_messages.extend(out)
                        continue

                    if msg_type == "text":
                        body = str((msg.get("text") or {}).get("body") or "").strip()
                        evt, out = await self._handle_text_or_transcript(
                            sender=sender,
                            text=body,
                            source_kind="text",
                        )
                        events.append(evt)
                        outbound_messages.extend(out)
                        continue

                    if msg_type in ("image", "document"):
                        media_obj = msg.get(msg_type) or {}
                        caption = str(media_obj.get("caption") or "").strip()
                        filename = media_obj.get("filename")
                        mime_type = media_obj.get("mime_type")
                        media_bytes: bytes | None = None

                        try:
                            if honor_mock and media_obj.get("mock_base64"):
                                media_bytes = _decode_base64_bounded(str(media_obj["mock_base64"]))
                            elif media_obj.get("id") and configured:
                                media_bytes, downloaded_mime = await asyncio.to_thread(
                                    _graph_download_media, str(media_obj["id"])
                                )
                                mime_type = mime_type or downloaded_mime
                        except (ValueError, urllib.error.URLError, urllib.error.HTTPError):
                            out = [
                                await asyncio.to_thread(
                                    self.send_text,
                                    sender,
                                    "⚠️ Unable to process the uploaded media attachment.",
                                )
                            ]
                            events.append({"type": "media_error", "error": "media_processing_failed", "source": msg_type})
                            outbound_messages.extend(out)
                            continue

                        inv_format: InvoiceFormat = "photo" if msg_type == "image" else "scan"
                        parsed = parse_invoice_document(
                            raw_text=caption,
                            file_bytes=media_bytes,
                            filename=filename,
                            mime_type=mime_type,
                            invoice_format=inv_format,
                        )
                        invoice = _build_invoice_from_extraction(
                            parsed,
                            fallback_text=caption or f"WhatsApp {msg_type} upload",
                            invoice_format=inv_format,
                            content_bytes=media_bytes,
                        )
                        rec = await store.evaluate_single_invoice_async(invoice)
                        out = await asyncio.to_thread(self._dispatch_invoice_outcome, sender, rec)
                        events.append(
                            {
                                "type": "invoice_evaluated",
                                "invoice_id": rec.invoice.invoice_id,
                                "action": rec.decision.action,
                                "status": rec.status,
                                "source": msg_type,
                            }
                        )
                        outbound_messages.extend(out)
                        continue

                    if msg_type == "audio":
                        audio_obj = msg.get("audio") or {}
                        transcript = str(audio_obj.get("mock_transcript") or "").strip() if honor_mock else ""
                        if not transcript:
                            audio_b64 = audio_obj.get("mock_base64") if honor_mock else None
                            try:
                                if audio_b64:
                                    _decode_base64_bounded(str(audio_b64))
                                elif audio_obj.get("id") and configured:
                                    raw_audio, _ = await asyncio.to_thread(
                                        _graph_download_media, str(audio_obj["id"])
                                    )
                                    audio_b64 = base64.b64encode(raw_audio).decode("ascii")
                            except (ValueError, urllib.error.URLError, urllib.error.HTTPError):
                                out = [
                                    await asyncio.to_thread(
                                        self.send_text,
                                        sender,
                                        "⚠️ Unable to process the voice note attachment.",
                                    )
                                ]
                                events.append({"type": "media_error", "error": "audio_processing_failed", "source": "audio"})
                                outbound_messages.extend(out)
                                continue

                            if audio_b64:
                                asr = await asyncio.to_thread(
                                    transcribe_speech,
                                    VoiceTranscribeRequest(
                                        audio_base64=audio_b64,
                                        source_language="hi",
                                        audio_format="ogg",
                                    ),
                                )
                                transcript = asr.transcript

                        if not transcript:
                            out = [
                                self.send_text(
                                    sender,
                                    "Could not transcribe voice note. Please reply with text or tap a button.",
                                )
                            ]
                            events.append({"type": "audio_untranscribed"})
                            outbound_messages.extend(out)
                            continue

                        evt, out = await self._handle_text_or_transcript(
                            sender=sender,
                            text=transcript,
                            source_kind="voice_note",
                        )
                        evt["transcript"] = transcript
                        events.append(evt)
                        outbound_messages.extend(out)
                        continue

                    events.append({"type": "unsupported_message_type", "message_type": msg_type})

        return WhatsAppWebhookResult(
            status="ok",
            mode=mode,
            processed_messages=processed,
            events=events,
            outbound_messages=outbound_messages,
        )

    async def simulate_inbound(self, req: WhatsAppSimulateRequest) -> WhatsAppWebhookResult:
        """Build a standard Meta webhook payload from a developer simulation request and process it."""
        msg: dict[str, Any] = {
            "from": req.from_number,
            "id": f"wamid.sim.{uuid.uuid4().hex[:10]}",
            "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
        }

        if req.button_id:
            msg["type"] = "interactive"
            msg["interactive"] = {
                "type": "button_reply",
                "button_reply": {
                    "id": req.button_id,
                    "title": req.button_title or req.button_id,
                },
            }
        elif req.image_base64 or req.document_base64:
            is_image = bool(req.image_base64)
            msg["type"] = "image" if is_image else "document"
            msg[msg["type"]] = {
                "id": f"media.sim.{uuid.uuid4().hex[:8]}",
                "mime_type": req.mime_type or ("image/jpeg" if is_image else "application/pdf"),
                "filename": req.filename or ("bill.jpg" if is_image else "bill.pdf"),
                "caption": req.caption or req.text or "",
                "mock_base64": req.image_base64 or req.document_base64,
            }
        elif req.audio_base64 or req.mock_transcript:
            msg["type"] = "audio"
            msg["audio"] = {
                "id": f"audio.sim.{uuid.uuid4().hex[:8]}",
                "mime_type": req.mime_type or "audio/ogg",
                "mock_base64": req.audio_base64,
                "mock_transcript": req.mock_transcript,
            }
        else:
            msg["type"] = "text"
            msg["text"] = {"body": req.text or ""}

        webhook_payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "sim-waba",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "messages": [msg],
                            },
                        }
                    ],
                }
            ],
        }
        return await self.process_webhook_payload(webhook_payload, allow_mock_media=True)


whatsapp_service = WhatsAppService()
