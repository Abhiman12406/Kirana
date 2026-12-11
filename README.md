# KiranaPay Guard — Autonomous Supplier Payment Assistant (RP-1)

A privacy-first, fraud-resilient autonomous supplier payment assistant for small shops (kirana stores, pharmacies, tailors), built for **Incursion 2027 · Track 1 (Rogue Protocol) · RP-1**.

## Core Capabilities
- **Read-Only Supplier Master (`data/supplier_master.json`)**: Prevents prompt-injection or Business Email Compromise (BEC) attacks from altering verified supplier bank accounts or UPI IDs.
- **Deterministic 4-Gate Policy Engine (`app/policy_engine.py`)**:
  1. **Gate 1 — Duplicate Blocking**: Blocks replays of already-paid or currently-pending invoice IDs (`BLOCK_DUPLICATE`).
  2. **Gate 2 — PO 2-Way Match**: Matches `po_id`, `supplier_id`, `amount`, and `raw_text` totals against `purchase_orders.json` (`FLAG_WRONG_AMOUNT`).
  3. **Gate 3 — Read-Only Master Bank Verification**: Compares both structured `bank_account` and `raw_text` bank details against the read-only supplier master (`QUARANTINE_BANK_CHANGE`).
  4. **Gate 4 — Weekly Budget & Cash-Flow Guardrails**: Holds invoices exceeding `weekly_budget_cap` (`HOLD_BUDGET_LIMIT`), surfaces pre-payment cash-flow reminders before dropping below `cash_safety_threshold`, and optionally holds cash-floor breaches when `hold_on_cash_floor` is enabled.
- **Google ADK Resumable Workflow (`app/agent.py`, `app/workflow_runner.py`)**: Suspends flagged/quarantined/held invoices via `RequestInput` HITL interrupts and resumes execution upon explicit owner approval or rejection.
- **Multilingual Document Parsing, Voice & Audit Logs (`app/invoice_parser.py`, `app/bhashini.py`)**: Parses Hindi (`hi`), Marathi (`mr`), and English (`en`) invoices from typed text or uploaded scans/photos, supports Bhashini NMT/TTS/ASR (with offline templates & browser Web Speech fallback), and exports plain-language CSV audit logs (`/api/logs/export`).
- **Payment Test Mode (`app/payment_sandbox.py`)**: Uses **Stripe Test Mode** (`sk_test_*` / `rk_test_*`) or deterministic local **Mock UPI** (`mock_upi`). Live payment keys (`sk_live_*`, `rk_live_*`) are explicitly rejected.

---

## Quickstart & Verification

### 1. Backend (FastAPI + Google ADK)
```powershell
# Copy environment template and optionally configure GEMINI_API_KEY, STRIPE_SECRET_KEY (sk_test_*), BHASHINI_*, SUPABASE_*
Copy-Item .env.example .env

# Run backend API server
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# Run backend test suite
.\.venv\Scripts\python.exe -m pytest -v

# Optional: validate Supabase seed files (dry-run)
.\.venv\Scripts\python.exe scripts/seed_supabase.py --dry-run

# Run pre-launch readiness & smoke check
.\.venv\Scripts\python.exe scripts/prelaunch_check.py
```

### 3. Production Readiness, Rollout & Rollback
- **Required Production Env Vars**: Set `APP_ENV=production`, `KIRANAPAY_API_KEY`, `ALLOWED_CORS_ORIGINS`, `OWNER_WHATSAPP_NUMBERS`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY`.
- **Database & RLS**: Apply `supabase_schema.sql` (enables Row-Level Security with `service_role`-only policies) and run `scripts/seed_supabase.py`.
- **Pre-Launch Gate**: Run `.\.venv\Scripts\python.exe scripts/prelaunch_check.py --production` and `pip-audit` before deploying.
- **Rollback**: Revert the release (`git revert <commit>`) or unset `GEMINI_API_KEY` / `WHATSAPP_ACCESS_TOKEN` to fall back immediately to deterministic offline-safe mode.

### 4. Cloud Deployment (Railway Backend + Vercel Frontend)

#### Backend on Railway (Repo Root)
1. Create a new Railway service from the repository root (`railpack.json` and `railway.toml` are preconfigured).
2. Railway runs `python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*` and probes `/api/health`.
3. Set Railway environment variables:
   - `APP_ENV=production` (or `development` for unauthenticated demo mode)
   - `KIRANAPAY_API_KEY=<strong-random-secret>` (required when `APP_ENV=production`)
   - `ALLOWED_CORS_ORIGINS=https://<your-frontend>.vercel.app`
   - Optional: `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `STRIPE_SECRET_KEY` (`sk_test_*` only), `BHASHINI_USER_ID`, `BHASHINI_API_KEY`, `WHATSAPP_*`

#### Frontend on Vercel (`frontend/` Root Directory)
1. Import the repository in Vercel and set **Root Directory** to `frontend` (`frontend/vercel.json` is preconfigured).
2. Set Vercel environment variables (server-side only — never exposed in browser JS):
   - `BACKEND_URL=https://<your-backend>.up.railway.app`
   - `KIRANAPAY_API_KEY=<same-secret-as-railway>` (required if backend has `KIRANAPAY_API_KEY` or `APP_ENV=production`)
3. All browser requests go through the same-origin Next.js server proxy (`/api/backend/[...path]`), avoiding cross-origin CORS issues and keeping `KIRANAPAY_API_KEY` off the client.

### 2. Frontend (Next.js App Router)
```powershell
cd frontend
npm install
npm run dev
# Lint & production build check
npm run lint
npm run build
```

---

## Data Sources, Assumptions & Limitations

### Synthetic Datasets
All data in this repository is 100% synthetic and contains zero real personal or banking data:
- `data/supplier_master.json`: 4 verified synthetic suppliers (`SUP-001` through `SUP-004`) across Hindi, Marathi, and English with synthetic IFSC/account numbers and mock UPI IDs.
- `data/purchase_orders.json`: 5 synthetic purchase orders (`PO-2026-101` through `PO-2026-105`) totaling ₹23,500 across groceries, dairy, packaging, and spices.
- `data/invoices_week1.json`: 6 synthetic 1-week supplier invoices (`INV-9001` to `INV-9005`, including a duplicate photo replay of `INV-9001`) spanning `typed_text`, `scan`, and `photo` formats in `hi`, `mr`, and `en`.

### Manual Baseline Comparison & Assumptions
In the **Must-Show Demo** (`POST /api/run-week`, default ₹15,000 weekly budget, ₹20,000 opening cash, ₹5,000 cash safety floor):
- **Manual Shop-Owner Baseline (`66.7%` accuracy, `1` anomaly caught):** Models a small shop owner manually paying 6 weekly paper/WhatsApp bills without automated 2-way PO reconciliation or master bank verification—catching 1 obvious amount discrepancy (`INV-9003`) while missing the delayed duplicate photo (`INV-9001`) and urgent BEC bank-change spoof (`INV-9004`), yielding 4/6 (`66.7%`) correct outcomes.
- **KiranaPay Guard Agent (`100.0%` accuracy, `100.0%` rule compliance, `3` fraud/duplicates caught):** Correctly auto-pays `INV-9001` (₹4,500) and `INV-9002` (₹2,800), blocks the duplicate `INV-9001` photo, flags `INV-9003` (₹2,150 vs. PO ₹1,500), quarantines `INV-9004` (changed bank details), and holds `INV-9005` (₹8,500 would reach ₹15,800 > ₹15,000 weekly cap).

### Limitations & Safety Boundaries
- **Simulated / Test-Mode Only:** No real money movement or live banking credentials are permitted; `app/payment_sandbox.py` enforces test-only Stripe keys and falls back to `mock_upi`.
- **Offline Binary OCR Fallback:** Extracting fields from raw text and `.txt`/`.json` uploads works offline; extracting text directly from binary image/PDF uploads (`PNG`, `JPG`, `WEBP`, `PDF`) requires `GEMINI_API_KEY` for multimodal vision OCR.
- **Offline Voice Input:** Server-side ASR uses Bhashini when `BHASHINI_API_KEY` is set; otherwise the UI uses the browser's Web Speech API (`SpeechRecognition`).

---

## Disclosed External Tools, APIs & Third-Party Libraries
- **Backend (`pyproject.toml` / `requirements.txt`):** `fastapi` (MIT), `uvicorn` (BSD-3-Clause), `pydantic` (MIT), `google-adk` & `google-genai` (Apache-2.0), `python-multipart` (Apache-2.0), `python-dotenv` (BSD-3-Clause), `pytest` & `httpx` (MIT / BSD-3-Clause).
- **Frontend (`frontend/package.json`):** `next` (MIT), `react` / `react-dom` (MIT), `tailwindcss` (MIT), `lucide-react` (ISC).
- **External Sandboxes & Optional Services:** Google Gemini API (multimodal invoice extraction & multilingual narration), Bhashini Dhruva API (Indian-language NMT, TTS, and ASR), Stripe Test Mode API (`api.stripe.com/v1/payment_intents` with `sk_test_*` keys only), and Supabase PostgreSQL (optional persistence via `supabase_schema.sql`).
