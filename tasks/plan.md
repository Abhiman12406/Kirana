# Implementation Plan: KiranaPay Guard (RP-1)

## Overview
Build a full-stack autonomous supplier payment assistant for small shops (**RP-1**) using **Supabase** (PostgreSQL), **FastAPI** (4-gate policy engine + Razorpay Test Mode + Bhashini API), and **Next.js** (App Router + Tailwind CSS) to run the 1-week synthetic invoice demo end-to-end.

## Architecture Decisions
- **Read-Only Supplier Master:** The agent only reads `suppliers` from Supabase; bank-detail changes are quarantined for explicit owner approval rather than updating master data.
- **Deterministic 4-Gate Policy Engine:** Duplicate blocking, PO 2-way match, bank-detail verification, and weekly budget + cash-flow guardrails execute in pure Python before any payment call.
- **Graceful Sandbox Fallbacks:** Razorpay Test Mode and Bhashini API integrate via environment keys in `.env` with deterministic local mock fallbacks so the demo never stalls if external sandboxes rate-limit.
- **Vertical Slicing:** Each phase delivers a testable slice (DB + Policy Engine → Payment + API → Next.js Dashboard).

## Task List

### Phase 1: Foundation
- [x] Task 1: Supabase schema (`suppliers`, `purchase_orders`, `invoices`, `payment_logs`) & seed script
- [x] Task 2: Pydantic models & 4-Gate Policy Engine with `pytest` suite

### Checkpoint: Foundation
- [x] `pytest` passes all 4-gate policy tests; Supabase tables seeded with 1-week data (dry-run verified)

### Phase 2: Core Backend
- [x] Task 3: Razorpay Test Mode executor with local mock fallback
- [x] Task 4: FastAPI endpoints (batch run, owner approve/reject, plain-language log, CSV export, metrics)
- [x] Task 5: Bhashini API voice/multilingual helper endpoint

### Checkpoint: Core Backend
- [x] `uvicorn app.main:app` serves `/api/health`, `/api/run-week`, `/api/approve`, `/api/logs/export` cleanly

### Phase 3: Next.js Frontend
- [x] Task 6: Next.js App Router scaffold & typed API client
- [x] Task 7: 1-Week Batch Runner & Owner Approval Queue UI (with bank-change quarantine alerts)
- [x] Task 8: Plain-Language Audit Log, CSV Export, Bhashini Voice Bar & Baseline Metrics Panel

### Checkpoint: Complete
- [x] All 6 synthetic invoices match `expected_outcome` end-to-end in the Next.js UI
- [x] `npm run build` and `pytest -v` pass without errors

### Phase 4: Hero Feature & Demo Readiness (Extension)
- [x] Task 9: Composite & content-hash duplicate detection in `app/policy_engine.py` (catches re-photographed/re-formatted duplicate bills beyond exact `invoice_id`)
- [x] Task 10: WhatsApp-style Voice-Narrated Pre-Pay Card polish in `frontend/src/components/BillReviewCard.tsx` (prominent HI/MR/EN voice summary bar, `[TEST MODE — Stripe Sandbox]` badge, 2-button Approve/Reject)
- [x] Task 11: End-to-end verification (`pytest -v`, `npm run lint`, `npm run build`, and 6-invoice Must-Show Demo check)

### Checkpoint: Demo Ready
- [x] All Phase 4 tests & frontend build pass without errors
- [x] 3-minute Must-Show Demo verified end-to-end with Stripe Test Mode / `mock_upi` fallback

## Risks and Mitigations
| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| Missing/expired Razorpay or Bhashini API keys during demo | High | Built-in local sandbox fallback triggered automatically when env keys are absent |
| Supabase connection latency or RLS blocking writes | Med | Use service-role key on FastAPI backend only; keep `suppliers` read-only in policy layer |
| Next.js CORS issues with FastAPI | Low | Enable `CORSMiddleware` in FastAPI for `http://localhost:3000` |
