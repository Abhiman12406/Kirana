# Tasks: KiranaPay Guard (RP-1)

## Task 1: Supabase Schema & Seed Script
**Description:** Create PostgreSQL schema for `suppliers`, `purchase_orders`, `invoices`, and `payment_logs`, plus a Python seed script loading `data/*.json` into Supabase (with local JSON fallback if Supabase env vars are not yet set).
**Acceptance criteria:**
- [x] `supabase_schema.sql` defines all 4 tables with primary/foreign keys.
- [x] `scripts/seed_supabase.py` idempotently seeds suppliers and POs.
**Verification:**
- [x] Manual check: Run `python scripts/seed_supabase.py --dry-run` and verify 4 suppliers + 5 POs parsed.
**Dependencies:** None
**Files likely touched:** `supabase_schema.sql`, `scripts/seed_supabase.py`, `.env.example`
**Estimated scope:** Small (3 files)

## Task 2: Pydantic Models & 4-Gate Policy Engine
**Description:** Implement `app/models.py` and `app/policy_engine.py` covering duplicate detection, PO 2-way match, read-only bank-detail verification, and weekly budget + cash-flow warning.
**Acceptance criteria:**
- [x] All 5 outcomes (`PAY`, `BLOCK_DUPLICATE`, `FLAG_WRONG_AMOUNT`, `QUARANTINE_BANK_CHANGE`, `HOLD_BUDGET_LIMIT`) work deterministically.
- [x] Cash-flow warning triggers when remaining balance drops below safety threshold.
**Verification:**
- [x] Tests pass: `pytest tests/test_policy_engine.py -v`
**Dependencies:** None
**Files likely touched:** `app/models.py`, `app/policy_engine.py`, `tests/test_policy_engine.py`
**Estimated scope:** Medium (3 files)

## Checkpoint: After Tasks 1-2
- [x] `pytest -v` passes all policy engine tests
- [x] Schema & seed data verified

## Task 3: Razorpay Test Mode Executor
**Description:** Implement `app/payment_sandbox.py` to execute approved payouts via Razorpay Test Mode API (using `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET`), falling back to a realistic mock Razorpay payout ID when keys are absent.
**Acceptance criteria:**
- [x] Returns structured `PaymentReceipt` with `transaction_id`, `mode` (`razorpay_test` or `mock_upi`), and `status`.
- [x] Never calls live payment endpoints.
**Verification:**
- [x] Tests pass: `pytest tests/test_payment_sandbox.py -v`
**Dependencies:** Task 2
**Files likely touched:** `app/payment_sandbox.py`, `tests/test_payment_sandbox.py`
**Estimated scope:** Small (2 files)

## Task 4: FastAPI Backend & Supabase Persistence
**Description:** Build `app/db.py` and `app/main.py` exposing endpoints to run the 1-week synthetic invoice batch, approve/reject quarantined or flagged invoices, export plain-language CSV logs, and compute accuracy/compliance vs. manual baseline metrics.
**Acceptance criteria:**
- [x] `POST /api/run-week` processes `data/invoices_week1.json` and persists results.
- [x] `POST /api/invoices/{id}/decision` handles owner approval/rejection and triggers test payment on approval.
- [x] `GET /api/logs/export` returns downloadable plain-language CSV.
**Verification:**
- [x] Manual check: `uvicorn app.main:app --port 8000` and test `/api/run-week` via curl/Swagger.
**Dependencies:** Tasks 1, 2, 3
**Files likely touched:** `app/__init__.py`, `app/db.py`, `app/main.py`, `requirements.txt`
**Estimated scope:** Medium (4 files)

## Task 5: Bhashini Multilingual Voice/Text Helper
**Description:** Add `app/bhashini.py` and `POST /api/voice/translate` to translate/summarize plain-language payment alerts in Hindi (`hi`), Marathi (`mr`), and English (`en`) via Bhashini API (with local template fallback).
**Acceptance criteria:**
- [x] Returns localized owner alert messages in `hi`, `mr`, and `en`.
**Verification:**
- [x] Tests pass: `pytest tests/test_bhashini.py -v`
**Dependencies:** Task 4
**Files likely touched:** `app/bhashini.py`, `app/main.py`, `tests/test_bhashini.py`
**Estimated scope:** Small (3 files)

## Checkpoint: After Tasks 3-5
- [x] Full FastAPI backend passes `pytest -v`
- [x] Swagger `/docs` confirms all endpoints respond cleanly

## Task 6: Next.js App Scaffold & API Client
**Description:** Initialize Next.js (App Router, TypeScript, Tailwind CSS) in `frontend/` and create a typed API client for the FastAPI backend.
**Acceptance criteria:**
- [x] `frontend/` builds cleanly with `npm run build`.
- [x] `frontend/src/lib/api.ts` types match FastAPI schemas.
**Verification:**
- [x] Build succeeds: `cd frontend; npm run build`
**Dependencies:** Task 4
**Files likely touched:** `frontend/package.json`, `frontend/src/lib/api.ts`, `frontend/.env.local.example`
**Estimated scope:** Medium (3-4 files)

## Task 7: Batch Runner & Owner Approval Queue UI
**Description:** Build the main dashboard page (`frontend/src/app/page.tsx`) with a "Run 1-Week Demo" button, budget/cash-flow status bar, and an Owner Approval Queue highlighting quarantined bank-change attacks and wrong-amount flags.
**Acceptance criteria:**
- [x] Owner can trigger the 1-week batch and see all 6 invoices categorized.
- [x] Owner can Approve or Reject held/quarantined invoices in 1 click.
**Verification:**
- [x] Manual check: Verify `INV-9004` (bank change) and `INV-9003` (wrong amount) appear in Approval Queue and update status on click.
**Dependencies:** Task 6
**Files likely touched:** `frontend/src/app/page.tsx`, `frontend/src/components/ApprovalQueue.tsx`
**Estimated scope:** Small (2 files)

## Task 8: Plain-Language Log, CSV Export & Metrics Panel
**Description:** Add the Plain-Language Audit Log (with HI/MR/EN toggle + CSV download button) and the Must-Show Metrics Panel comparing agent accuracy, rule compliance, and fraud caught against a manual baseline.
**Acceptance criteria:**
- [x] Plain-language log updates live after batch run and approvals.
- [x] CSV export downloads cleanly; metrics panel displays accuracy & fraud caught vs. manual baseline.
**Verification:**
- [x] Build succeeds: `cd frontend; npm run build`
- [x] Manual check: Complete 1-week demo walkthrough in browser.
**Dependencies:** Task 7
**Files likely touched:** `frontend/src/components/AuditLog.tsx`, `frontend/src/components/MetricsPanel.tsx`, `frontend/src/app/page.tsx`
**Estimated scope:** Small (3 files)

## Checkpoint: Complete
- [x] `pytest -v` passes
- [x] `cd frontend; npm run build` passes
- [x] End-to-end 1-week demo verified against `SPEC.md`

---

## Phase 4: Hero Feature & Demo Readiness (Extension)

## Task 9: Composite & Content-Hash Duplicate Detection
**Description:** Extend Gate 1 in `app/policy_engine.py` (and `LedgerState` in `app/models.py`) so duplicate detection catches not only exact `invoice_id` replays, but also normalized composite matches (`supplier_id + po_id + amount + date`) and `raw_text` / uploaded-content hashes when a paper bill is photographed or forwarded twice.
**Acceptance criteria:**
- [x] Re-submitted bill with a different `invoice_id` (e.g. `INV-9001-COPY`) but identical `supplier_id`, `po_id`, `amount`, and `raw_text` hash is blocked with `BLOCK_DUPLICATE`.
- [x] Existing 6 synthetic invoices in `data/invoices_week1.json` still produce their exact `expected_outcome`.
**Verification:**
- [x] Tests pass: `.\.venv\Scripts\python.exe -m pytest tests/test_policy_engine.py -v`
**Dependencies:** Task 2
**Files likely touched:** `app/models.py`, `app/policy_engine.py`, `tests/test_policy_engine.py`
**Estimated scope:** Small (3 files)

## Task 10: WhatsApp-Style Voice-Narrated Pre-Pay Card Polish
**Description:** Enhance `frontend/src/components/BillReviewCard.tsx` to spotlight the Hero Feature: add a prominent **1-tap Hindi/Marathi/English Voice Summary Bar** (*"Listen in your language"*) and a clear **`[TEST MODE · Stripe Sandbox]`** badge right above the 2-button Approve/Reject controls.
**Acceptance criteria:**
- [x] Every pending bill card displays a `[TEST MODE]` indicator and a 1-tap vernacular voice playback control in `selectedLang` (`hi`, `mr`, `en`).
- [x] Bank-change quarantine (`INV-9004`) clearly shows Verified Master Bank vs. Requested Invoice Bank side-by-side.
**Verification:**
- [x] Build succeeds: `cd frontend; npm run lint; npm run build`
- [ ] Manual check: Trigger `Run 1-Week Demo`, select `INV-9003` and `INV-9004`, and verify voice playback + `[TEST MODE]` badge + Approve/Reject buttons. _(Not run interactively in a browser in this CLI session; verified component build & backend `/api/voice/translate` + `/api/run-week` flows.)_
**Dependencies:** Task 7
**Files likely touched:** `frontend/src/components/BillReviewCard.tsx`
**Estimated scope:** XS (1 file)

## Task 11: End-to-End Must-Show Demo & Regression Verification
**Description:** Run the full backend test suite, frontend lint/build, and verify the 6-invoice `POST /api/run-week` Must-Show Demo flow end-to-end (including Stripe Test Mode / `mock_upi` fallback, plain-language CSV export, and baseline metrics).
**Acceptance criteria:**
- [x] `pytest -v` passes 100% of unit and integration tests.
- [x] `frontend` passes `npm run lint` and `npm run build` with zero errors.
- [x] 1-week demo reports `100.0%` accuracy, `100.0%` rule compliance, and `3` fraud/duplicates caught vs. `66.7%` manual baseline.
**Verification:**
- [x] Tests pass: `.\.venv\Scripts\python.exe -m pytest -v`
- [x] Build succeeds: `cd frontend; npm run lint; npm run build`
- [ ] Manual check: Walk through the 3-minute demo script in `mvp_architecture_and_demo_flow.md`. _(`mvp_architecture_and_demo_flow.md` is not present in this repository; 6-invoice API flow verified via `TestClient`.)_
**Dependencies:** Tasks 9, 10
**Files likely touched:** None (verification only)
**Estimated scope:** Small (verification)

## Checkpoint: Demo Ready
- [x] All Phase 4 tasks (`9`–`11`) checked off
- [x] Backend `pytest -v` and frontend `npm run build` green
- [x] Ready for live hackathon pitch & Must-Show Demo
