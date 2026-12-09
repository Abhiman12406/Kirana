# KiranaPay Guard — In-Depth Technical & Project Report
**Incursion 2027 · Track 1 (Rogue Protocol) · RP-1: Autonomous Supplier Payment Assistant for Small Shops**

---

## 1. Executive Summary & Problem Statement

Small Indian retail shops (kirana stores, pharmacies, tailors) settle dozens of supplier invoices every week using handwritten *kaccha parchi* slips, WhatsApp bill photos, physical *bahi-khata* notebooks, and manual UPI/bank transfers. Because they cannot afford enterprise ERPs or dedicated accountants, this manual workflow causes four severe operational and financial failures:

1. **Duplicate & Replay Payments:** Suppliers re-send bills on WhatsApp or shopkeepers photograph the same paper bill twice—sometimes under a slightly different reference—resulting in double payouts.
2. **Wrong-Amount & Rate Mismatches:** Bills arriving in Hindi (`hi`), Marathi (`mr`), or English (`en`) frequently diverge from agreed Purchase Order (PO) amounts or contain conflicting totals in the document text.
3. **Business Email Compromise (BEC) / "New Bank Details" Fraud:** Attackers spoof a supplier's invoice or WhatsApp message requesting payment to a new bank account or UPI ID. According to RBI disclosures, India recorded **12.64 lakh UPI fraud cases totaling ₹981 crore in FY2024–25** (following ₹1,087 crore in FY2023–24), while Grant Thornton Bharat's fraud survey found **71% of cyber-affected Indian organizations experienced BEC**.
4. **App Fatigue & Cash-Flow Blindness:** Existing tools either lack AP fraud checks (Khatabook, OkCredit) or require English ERP "Review & Save" dashboards (Vyapar, myBillBook, Zoho Books) that busy shopkeepers abandon. Without automated budget and cash-floor checks, large weekly settlements can leave a shop short on working capital.

**KiranaPay Guard** solves this by combining **zero-friction multilingual ingestion** (web drawer + WhatsApp) with a **deterministic 4-gate policy engine**, **Google ADK resumable Human-in-the-Loop (HITL) approvals**, **Bhashini Hindi/Marathi/English voice narration**, and **Stripe Test Mode / Mock UPI** execution.

---

## 2. In-Depth Application Architecture

### 2.1 High-Level System Architecture

The core architectural principle is **LLM-Assisted, Deterministically Gated Execution**: AI models (`Gemini` / `Google ADK`) parse unstructured bills and generate plain-language vernacular explanations, **but an LLM can never directly trigger a payment or mutate the supplier master**. Every rupee movement must pass all 4 deterministic Python gates in [app/policy_engine.py](file:///C:/Users/Asus/Desktop/Hack/app/policy_engine.py) and, for any anomaly, receive explicit owner approval.

```mermaid
flowchart TB
    subgraph Channels["1. Ingestion & Owner Channels"]
        UI["Next.js 16 Owner Dashboard\n(DashboardClient, ScanBillDrawer,\nBillReviewCard, AssistantChatCard)"]
        WA["WhatsApp Business Cloud API\n(/api/whatsapp/webhook + /simulate\nText, Photo, Voice Note, 2-Button Reply)"]
    end

    subgraph Parsing["2. Multilingual Parsing & Voice Layer"]
        Parser["Invoice Parser (app/invoice_parser.py)\nGemini Vision OCR + Offline Regex Fallback\n(hi / mr / en)"]
        Bhashini["Bhashini Dhruva API (app/bhashini.py)\nNMT + TTS + ASR\n(Offline Templates + Web Speech Fallback)"]
    end

    subgraph Orchestration["3. FastAPI + Google ADK Orchestration"]
        API["FastAPI Server (app/main.py)\n21 REST & Webhook Endpoints"]
        ADK["Google ADK WorkflowRunner\n(app/workflow_runner.py + app/agent.py)\nResumable RequestInput HITL Interrupts"]
    end

    subgraph Guardrails["4. Deterministic 4-Gate Policy Engine (app/policy_engine.py)"]
        G1["Gate 1: Duplicate Shield\nInvoice ID + Composite Key +\nSHA-256 Content Hash"]
        G2["Gate 2: PO 2-Way Match\nPO Existence, Supplier ID,\nAmount & Raw-Text Check"]
        G3["Gate 3: Bank Verification\nStructured + Raw-Text Bank Diff\nvs Read-Only Supplier Master"]
        G4["Gate 4: Budget & Cash-Flow\nWeekly Cap + Cash Safety Floor\n+ Optional Hold-on-Floor"]
        G1 --> G2 --> G3 --> G4
    end

    subgraph Execution["5. Persistence & Payment Test Mode"]
        DB["Store (app/db.py)\nSupabase PostgreSQL / Local State\n+ Read-Only supplier_master.json"]
        Pay["Payment Sandbox (app/payment_sandbox.py)\nStripe Test Mode (sk_test_*)\n-> Mock UPI Fallback (pay_mock_*)"]
    end

    UI -->|REST JSON / Multipart| API
    WA -->|Webhook / Simulate| API
    API --> Parser
    API --> Bhashini
    API --> ADK
    ADK --> G1
    G4 -->|PAY| Pay
    G4 -->|FLAG / QUARANTINE / HOLD| ADK
    ADK -->|HITL Voice + Pre-Pay Card| WA
    ADK -->|HITL Approval Queue| UI
    Pay --> DB
    ADK --> DB
```

### 2.2 Closed-Loop HITL Sequence (Invoice-to-Payout Flow)

```mermaid
sequenceDiagram
    actor Owner as Shop Owner (Kirana)
    participant Channel as WhatsApp / Next.js UI
    participant API as FastAPI (app/main.py)
    participant ADK as ADK WorkflowRunner
    participant Gate as 4-Gate Policy Engine
    participant Voice as Bhashini TTS/ASR
    participant Pay as Stripe Test / Mock UPI

    Owner->>Channel: Sends bill photo / text (hi/mr/en)
    Channel->>API: POST /api/whatsapp/webhook or /api/invoices/evaluate
    API->>ADK: run_invoice(invoice, ledger_state)
    ADK->>Gate: evaluate_invoice(invoice, state)

    alt Passes All 4 Gates (action == PAY)
        Gate-->>ADK: PAY + optional cash_flow_warning
        ADK->>Pay: execute_test_payment(sk_test_* or mock_upi)
        Pay-->>ADK: PaymentReceipt (transaction_id)
        ADK-->>Channel: Plain-language confirmation + receipt
    else Anomaly Detected (FLAG / QUARANTINE / HOLD)
        Gate-->>ADK: requires_owner_approval = True
        ADK->>ADK: Pause session via RequestInput (interrupt_id)
        ADK->>Voice: synthesize_speech(hi/mr/en plain-language warning)
        Voice-->>Channel: Audio voice note + 2-Button Pre-Pay Card
        Owner->>Channel: Taps "Approve" / "Reject" or sends voice ("Haan" / "Roko")
        Channel->>API: POST /api/invoices/{id}/decision or WhatsApp reply
        API->>ADK: resume_invoice(session_id, interrupt_id, approved)
        alt Owner Approves
            ADK->>Pay: execute_test_payment()
            Pay-->>API: PaymentReceipt logged
        else Owner Rejects
            ADK->>Gate: clear_pending_invoice() (releases fingerprints)
        end
    end
```

---

## 3. Deep-Dive: How Every Feature Works

### Feature 1: Multilingual Invoice Parsing (`app/invoice_parser.py`)
- **Supported Inputs:** Typed text, `.txt`/`.json` uploads, and binary image/PDF scans (`PNG`, `JPG`, `WEBP`, `PDF`) in **Hindi (`hi`)**, **Marathi (`mr`)**, and **English (`en`)**.
- **Two-Tier Extraction:**
  1. **Multimodal Vision OCR (`Gemini`):** When `GEMINI_API_KEY` is configured, uploaded binary images/PDFs are parsed into structured `ParsedInvoiceExtraction` fields (`invoice_id`, `supplier_id`, `po_id`, `amount`, `bank_account`, `language`, `raw_text`).
  2. **Deterministic Offline Fallback:** Extracts amounts (`extract_amounts_from_text`) and bank account / UPI strings (`extract_bank_accounts_from_text`) directly from `raw_text` using regex patterns, enabling 100% offline execution for text/JSON demos and unit tests.
- **Language Detection:** `detect_invoice_language()` inspects Devanagari character ranges and Marathi/Hindi lexical markers to auto-select `hi`, `mr`, or `en` for downstream voice narration.

---

### Feature 2: Deterministic 4-Gate Policy Engine (`app/policy_engine.py` & `app/models.py`)
Every invoice passes sequentially through four pure-Python gates in `evaluate_invoice(invoice, state)`:

1. **Gate 1 — Duplicate Shield (`_check_duplicate_gate` -> `BLOCK_DUPLICATE`):**
   - **Exact & Normalized ID Check:** Checks `invoice.invoice_id` (case/punctuation-normalized via `_normalize_token`) against both `state.paid_invoice_ids` and `state.pending_invoice_ids`.
   - **Composite Fingerprint Check:** Computes `compute_composite_key(invoice)` from `(supplier_id, po_id, amount, date)` and checks `paid_composite_keys` and `pending_composite_keys`. This catches a re-submitted bill even if the sender or OCR assigned a brand-new ID like `INV-9001-COPY`.
   - **Content-Hash Check:** `collect_content_hashes(invoice)` hashes normalized `raw_text` and uploaded file bytes (SHA-256) against `paid_content_hashes` and `pending_content_hashes` to block re-photographed or re-forwarded duplicates.
   - **Safe Rejection Cleanup:** When an owner rejects a pending invoice, `clear_pending_invoice()` removes its fingerprints *only* if no other pending invoice shares them.

2. **Gate 2 — PO 2-Way Match (`_check_po_gate` -> `FLAG_WRONG_AMOUNT`):**
   - Verifies that `invoice.po_id` exists in `state.purchase_orders` and that `po.supplier_id == invoice.supplier_id`.
   - Compares `abs(invoice.amount - po.expected_amount) <= 0.01` (`AMOUNT_TOLERANCE`).
   - **Document Cross-Check:** Calls `extract_amounts_from_text(invoice.raw_text)` and flags any discrepancy between the structured `invoice.amount` and amounts printed inside `raw_text`.

3. **Gate 3 — Read-Only Master Bank Verification (`_check_bank_gate` -> `QUARANTINE_BANK_CHANGE`):**
   - Looks up `invoice.supplier_id` in the **read-only** `state.suppliers` master (`data/supplier_master.json`) and requires `supplier.status == "verified"`.
   - Checks **both** `extract_bank_accounts_from_text(invoice.raw_text)` and `invoice.bank_account` against `supplier.bank_account`.
   - Any mismatch immediately quarantines the invoice for explicit owner approval while keeping `supplier_master.json` immutable—neutralizing BEC and prompt-injection bank-swap attacks.

4. **Gate 4 — Weekly Budget & Cash-Flow Guardrail (`_check_budget_gate` -> `HOLD_BUDGET_LIMIT` / `PAY`):**
   - **Weekly Budget Cap:** Checks `state.spent_this_week + invoice.amount > state.weekly_budget_cap` (default ₹15,000). If exceeded, holds the invoice (`HOLD_BUDGET_LIMIT`).
   - **Cash-Flow Safety Floor (Bonus):** Computes `projected_cash = state.cash_balance - invoice.amount`. If `projected_cash < state.cash_safety_threshold` (default ₹5,000), attaches a plain-language `cash_flow_warning_message`; if `state.hold_on_cash_floor` is enabled, it holds the payment for owner confirmation.

---

### Feature 3: Google ADK Resumable HITL Workflow (`app/agent.py`, `app/workflow_runner.py`, `app/tools.py`)
- `WorkflowRunnerService` wraps Google ADK's `InMemoryRunner` around `adk_app`.
- When `evaluate_invoice()` returns `requires_owner_approval=True`, the workflow suspends execution using an ADK `RequestInput` interrupt and returns `(paused=True, interrupt_id=...)` while persisting the pending record in `app/db.py`.
- When the owner decides via the Dashboard or WhatsApp, `resume_invoice(session_id, interrupt_id, approved, note)` resumes the exact suspended ADK session—either executing the payout (`approved=True`) or releasing the pending fingerprints (`approved=False`).
- `app/tools.py` also powers the multilingual assistant chat (`POST /api/agent/chat`) with read-only tools (`lookup_purchase_order`, `lookup_supplier_master`, `list_week1_invoices_tool`, `localize_payment_alert`).

---

### Feature 4: WhatsApp Voice-Narrated Pre-Pay Verification Card (`app/whatsapp.py`, `app/bhashini.py`, `BillReviewCard.tsx`)
This is our **single highest-impact UX feature**, meeting low-tech shopkeepers inside WhatsApp and a clean mobile-ready card:
- **WhatsApp Cloud API + Local Simulator (`app/whatsapp.py`):**
  - Supports Meta webhook verification (`GET /api/whatsapp/webhook`), optional HMAC-SHA256 signature validation (`POST /api/whatsapp/webhook`), and a zero-setup local demo endpoint (`POST /api/whatsapp/simulate`) with an inspectable outbox (`/api/whatsapp/outbox`).
  - Accepts inbound text, bill photos/documents, interactive button replies, and **voice notes**.
  - **Voice-Note Intent Parsing:** Transcribes voice replies via Bhashini ASR and matches Hindi, Marathi, and English keywords (`_APPROVE_KEYWORDS`: `"haan"`, `"bhej do"`, `"होय"`, `"मंजूर"`, `"approve"`; `_REJECT_KEYWORDS`: `"roko"`, `"nahi"`, `"नको"`, `"रोको"`, `"reject"`).
- **Bhashini Multilingual Voice (`app/bhashini.py`):**
  - Calls Bhashini Dhruva (`https://dhruva-api.bhashini.gov.in/services/inference/pipeline`) for **NMT** (`indictrans-v2`), **TTS** (`indic-tts-coqui`), and **ASR** (`conformer-hi`, `conformer-multilingual-indo_aryan`, `whisper-medium-en`).
  - Gracefully falls back to localized EN/HI/MR templates and browser Web Speech API when Bhashini credentials are unset.
- **Dashboard Pre-Pay Card (`frontend/src/components/BillReviewCard.tsx`):**
  - Displays a prominent **`[TEST MODE · Stripe Sandbox]`** badge, a **1-tap Hindi/Marathi/English Voice Summary Bar** (`useVoicePlayback`), a **side-by-side Verified Master Bank vs. Requested Invoice Bank diff** on quarantined bills, cash-floor warnings, and 1-click **Approve / Reject** buttons.

---

### Feature 5: Stripe Test Mode & Mock UPI Payment Sandbox (`app/payment_sandbox.py`)
- `execute_test_payment()` validates `amount > 0` and checks `STRIPE_SECRET_KEY`.
- **Strict Test-Only Guard:** `_is_test_key()` accepts *only* `sk_test_*` or `rk_test_*` keys (rejecting `sk_live_*` / `rk_live_*`).
- **Stripe Test Mode Execution:** Posts to `https://api.stripe.com/v1/payment_intents` with `amount` in paise (`currency=inr`), `payment_method=pm_card_visa`, `confirm=true`, and invoice/supplier metadata.
- **Deterministic Mock UPI Fallback:** If `STRIPE_SECRET_KEY` is unset or the Stripe endpoint is unreachable during a demo, it returns a deterministic `PaymentReceipt` (`mode="mock_upi"`, `transaction_id="pay_mock_<sha256[:12]>"`).

---

### Feature 6: Plain-Language Audit Log, CSV Export & Baseline Metrics (`app/main.py`, `app/db.py`, `supabase_schema.sql`)
- Every evaluation, auto-payment, block, quarantine, hold, and owner decision generates a `PaymentLogEntry` in plain language.
- `GET /api/logs/export` streams a downloadable CSV audit log for the shop owner.
- `GET /api/metrics` and `POST /api/run-week` compute live **invoice-matching accuracy**, **approval-rule compliance**, and **fraud/duplicates caught** compared against a **manual shop-owner baseline (`66.7%` accuracy, `1` anomaly caught)** vs. **KiranaPay Guard (`100.0%` accuracy, `100.0%` rule compliance, `3` fraud/duplicates caught)** across the 6 synthetic invoices in `data/invoices_week1.json`.

---

## 4. Verification & Build Status
- **Backend Test Suite (`.\.venv\Scripts\python.exe -m pytest -v`):** **45 passed in 11.92s** across:
  - `tests/test_api.py` (9 tests)
  - `tests/test_bhashini.py` (5 tests)
  - `tests/test_invoice_parser.py` (4 tests)
  - `tests/test_payment_sandbox.py` (4 tests)
  - `tests/test_policy_engine.py` (12 tests)
  - `tests/test_whatsapp.py` (6 tests)
  - `tests/test_workflow_agent.py` (5 tests)
- **Frontend Production Build (`npm run build` in `frontend/`):** Compiled and built cleanly (`Next.js 16.5.0 (Turbopack)`).
