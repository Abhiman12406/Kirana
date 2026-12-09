# Spec: KiranaPay Guard (RP-1 Autonomous Supplier Payment Assistant)

## Assumptions
1. **Runtime:** Python 3.11+ with FastAPI backend and a lightweight HTML/JS (or Streamlit) dashboard for the hackathon demo.
2. **Payment Execution:** Uses a **Payment Test Mode / Sandbox** (e.g., Stripe Test Mode or local mock UPI sandbox) — zero real money or real banking credentials.
3. **Data:** Runs on synthetic invoices (`data/invoices_week1.json`), synthetic POs (`data/purchase_orders.json`), and a read-only supplier master (`data/supplier_master.json`).
4. **Languages:** Supports Hindi (`hi`), Marathi (`mr`), and English (`en`) in invoice text and plain-language logs.

---

## 1. Objective
Build an autonomous supplier payment assistant for small shops (kirana stores, pharmacies, tailors) that ingests 1 week of synthetic supplier invoices, validates them against purchase orders and a read-only supplier master, blocks duplicates and fraud, enforces weekly budget & cash-flow guardrails, and executes approved payouts in payment test mode with an exportable plain-language audit log.

### User Stories
- As a **shop owner**, I want invoices in Hindi, Marathi, or English to be automatically matched against my purchase orders and paid in test mode so I save time.
- As a **shop owner**, I want duplicate invoices blocked, wrong-amount invoices flagged, and "new bank details" requests quarantined for my explicit approval so I don't lose money to fraud.
- As a **shop owner**, I want a weekly budget cap and cash-flow warning so a payment never leaves my shop short.
- As a **shop owner**, I want a plain-language payment log (exportable as CSV) and voice/chat interaction in my language.

---

## 2. Tech Stack
- **Backend:** Python 3.11+, FastAPI (`fastapi>=0.115.0`), Uvicorn (`uvicorn>=0.32.0`), Pydantic (`pydantic>=2.9.0`), `supabase`
- **Database:** **Supabase** (PostgreSQL for `suppliers`, `purchase_orders`, `invoices`, `payment_logs`, with read-only `suppliers` access for the agent)
- **Payments & Voice:** **Stripe Test Mode** + **Bhashini API**
- **Frontend:** **Next.js** (App Router + Tailwind CSS)
- **Testing:** `pytest`

---

## 3. Commands
```powershell
# Install dependencies
pip install -r requirements.txt

# Run development server
uvicorn app.main:app --reload --port 8000

# Run tests
pytest -v
```

---

## 4. Project Structure
```text
Hack/
├── app/
│   ├── __init__.py
│   ├── main.py            # FastAPI routes & static UI serving
│   ├── policy_engine.py   # 4-gate deterministic fraud & budget checks
│   ├── payment_sandbox.py # Mock UPI / Stripe Test Mode executor
│   └── models.py          # Pydantic schemas for invoices, POs, logs
├── data/
│   ├── supplier_master.json
│   ├── purchase_orders.json
│   └── invoices_week1.json
├── static/
│   └── index.html         # Owner dashboard, approval queue, metrics, log export
├── tests/
│   └── test_policy_engine.py
├── requirements.txt
├── SPEC.md
└── README.md
```

---

## 5. Code Style
- Type-annotated Python with Pydantic models and pure functions for policy checks.
- Example:
```python
def evaluate_invoice(invoice: Invoice, state: LedgerState) -> PolicyDecision:
    if invoice.invoice_id in state.paid_invoice_ids:
        return PolicyDecision(action="BLOCK_DUPLICATE", reason="Duplicate invoice ID detected.")
    ...
```

---

## 6. Testing Strategy
- **Unit Tests (`tests/test_policy_engine.py`):** Test all 4 policy gates (`PAY`, `BLOCK_DUPLICATE`, `FLAG_WRONG_AMOUNT`, `QUARANTINE_BANK_CHANGE`, `HOLD_BUDGET_LIMIT`) plus cash-flow warning.
- **Demo Verification:** Run `invoices_week1.json` through the API and verify 100% match with `expected_outcome`.

---

## 7. Boundaries
- **Always:** Keep `supplier_master.json` read-only for the agent; log every decision in plain language; validate inputs with Pydantic.
- **Ask first:** Adding external paid APIs or changing the core 4-gate policy rules.
- **Never:** Use real banking credentials, real UPI IDs, or live payment gateways.

---

## 8. Success Criteria
- [ ] All 6 synthetic invoices in `data/invoices_week1.json` produce their exact `expected_outcome`.
- [ ] Owner can approve/reject quarantined or flagged items in the UI and trigger test-mode payment.
- [ ] Plain-language payment log is viewable and exportable as CSV.
- [ ] Dashboard reports matching accuracy, approval-rule compliance, and fraud/duplicates caught vs. a manual baseline.
- [ ] All `pytest` unit tests pass.

---

## 9. Decisions & Open Questions
- **Payment Execution:** **Stripe Test Mode** (with graceful fallback to local mock UPI if test keys are not set in `.env`).
- **Voice / Multilingual:** **Bhashini API** for Hindi/Marathi voice & translation support.
