-- KiranaPay Guard (RP-1) Supabase PostgreSQL Schema
-- Note: `suppliers` is read-only for the payment agent to prevent BEC/prompt-injection bank changes.

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('hi', 'mr', 'en')),
    bank_account TEXT NOT NULL,
    upi_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'verified',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id) ON DELETE RESTRICT,
    expected_amount NUMERIC(12, 2) NOT NULL CHECK (expected_amount >= 0),
    items JSONB NOT NULL DEFAULT '[]'::jsonb,
    po_date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS invoices (
    id BIGSERIAL PRIMARY KEY,
    invoice_id TEXT NOT NULL,
    po_id TEXT NOT NULL REFERENCES purchase_orders(po_id) ON DELETE RESTRICT,
    supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id) ON DELETE RESTRICT,
    language TEXT NOT NULL CHECK (language IN ('hi', 'mr', 'en')),
    format TEXT NOT NULL CHECK (format IN ('typed_text', 'scan', 'photo')),
    raw_text TEXT NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
    bank_account TEXT NOT NULL,
    invoice_date DATE NOT NULL,
    decision TEXT NOT NULL CHECK (
        decision IN (
            'PAY',
            'BLOCK_DUPLICATE',
            'FLAG_WRONG_AMOUNT',
            'QUARANTINE_BANK_CHANGE',
            'HOLD_BUDGET_LIMIT',
            'APPROVED_BY_OWNER',
            'REJECTED_BY_OWNER'
        )
    ),
    reason TEXT NOT NULL,
    cash_flow_warning BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL DEFAULT 'processed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_invoices_invoice_id ON invoices(invoice_id);
CREATE INDEX IF NOT EXISTS idx_invoices_decision ON invoices(decision);

CREATE TABLE IF NOT EXISTS payment_logs (
    id BIGSERIAL PRIMARY KEY,
    invoice_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id) ON DELETE RESTRICT,
    action TEXT NOT NULL,
    amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    transaction_id TEXT,
    payment_mode TEXT,
    plain_language_message TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('hi', 'mr', 'en')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_payment_logs_invoice_id ON payment_logs(invoice_id);

-- Row-Level Security: deny anon/authenticated client access; only service_role backend may read/write.
ALTER TABLE suppliers ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE payment_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_role_all_suppliers ON suppliers;
CREATE POLICY service_role_all_suppliers ON suppliers
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all_purchase_orders ON purchase_orders;
CREATE POLICY service_role_all_purchase_orders ON purchase_orders
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all_invoices ON invoices;
CREATE POLICY service_role_all_invoices ON invoices
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all_payment_logs ON payment_logs;
CREATE POLICY service_role_all_payment_logs ON payment_logs
    FOR ALL TO service_role USING (true) WITH CHECK (true);
