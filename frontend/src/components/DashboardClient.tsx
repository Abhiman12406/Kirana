"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { motionTokens, springs } from "@/lib/motion-tokens";
import { useSafeMotion } from "@/hooks/use-reduced-motion";
import {
  ApiError,
  downloadLogsCsv,
  fetchAgentTopology,
  fetchHealth,
  fetchInvoices,
  fetchLogs,
  fetchMetrics,
  fetchPurchaseOrders,
  fetchSuppliers,
  runWeekBatch,
  submitOwnerDecision,
  type AgentTopologyResponse,
  type EvaluateInvoiceResponse,
  type HealthStatus,
  type LanguageCode,
  type MetricsSummary,
  type PaymentLogEntry,
  type ProcessedInvoiceRecord,
  type PurchaseOrder,
  type Supplier,
} from "@/lib/api";
import { BillReviewCard } from "@/components/BillReviewCard";
import {
  BillsListCard,
  type QueueFilter,
} from "@/components/BillsListCard";
import { BottomToolsStrip } from "@/components/BottomToolsStrip";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { LedgerHeader } from "@/components/LedgerHeader";
import { ScanBillDrawer } from "@/components/ScanBillDrawer";
import { getErrorMessage } from "@/lib/format";

const DEFAULT_BUDGET_CAP = 15000;
const DEFAULT_CASH_BALANCE = 20000;
const DEFAULT_CASH_THRESHOLD = 5000;
const CONNECTION_ERROR_HINT =
  "Cannot reach the KiranaPay Guard backend API. Ensure the backend service is running and BACKEND_URL is configured.";

function pickDefaultRecord(
  records: ProcessedInvoiceRecord[]
): ProcessedInvoiceRecord | null {
  return (
    records.find((r) => r.decision.action === "QUARANTINE_BANK_CHANGE") ??
    records.find((r) => r.status === "pending_approval") ??
    records[0] ??
    null
  );
}

export function DashboardClient() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [topology, setTopology] = useState<AgentTopologyResponse | null>(null);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrder[]>([]);
  const [records, setRecords] = useState<ProcessedInvoiceRecord[]>([]);
  const [logs, setLogs] = useState<PaymentLogEntry[]>([]);
  const [metrics, setMetrics] = useState<MetricsSummary | null>(null);

  const [selectedRecordId, setSelectedRecordId] = useState<number | null>(null);
  const [queueFilter, setQueueFilter] = useState<QueueFilter>("ALL");
  const [selectedLang, setSelectedLang] = useState<LanguageCode>("en");
  const [showLimits, setShowLimits] = useState(false);
  const [showScanBill, setShowScanBill] = useState(false);

  const [weeklyBudgetCap, setWeeklyBudgetCap] = useState(DEFAULT_BUDGET_CAP);
  const [cashBalance, setCashBalance] = useState(DEFAULT_CASH_BALANCE);
  const [cashSafetyThreshold, setCashSafetyThreshold] = useState(
    DEFAULT_CASH_THRESHOLD
  );
  const [holdOnCashFloor, setHoldOnCashFloor] = useState(false);

  const [isInitialLoading, setIsInitialLoading] = useState(true);
  const [isRunningBatch, setIsRunningBatch] = useState(false);
  const [isExportingCsv, setIsExportingCsv] = useState(false);
  const [submittingInvoiceId, setSubmittingInvoiceId] = useState<string | null>(
    null
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);

  const safeBanner = useSafeMotion(motionTokens.distance.sm);
  const scanTriggerRef = useRef<HTMLButtonElement | null>(null);
  const queueSectionRef = useRef<HTMLDivElement | null>(null);
  const reviewSectionRef = useRef<HTMLDivElement | null>(null);

  const suppliersById = useMemo(
    () =>
      Object.fromEntries(suppliers.map((s) => [s.supplier_id, s])) as Record<
        string,
        Supplier
      >,
    [suppliers]
  );

  const selectedRecord = useMemo(() => {
    if (records.length === 0) return null;
    if (selectedRecordId != null) {
      const found = records.find((r) => r.record_id === selectedRecordId);
      if (found) return found;
    }
    return pickDefaultRecord(records);
  }, [records, selectedRecordId]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      fetchHealth(),
      fetchAgentTopology(),
      fetchSuppliers(),
      fetchPurchaseOrders(),
      fetchInvoices(),
      fetchLogs(),
      fetchMetrics(),
    ])
      .then(([h, topo, sups, pos, invs, lg, met]) => {
        if (cancelled) return;
        setHealth(h);
        setTopology(topo);
        setSuppliers(sups);
        setPurchaseOrders(pos);
        setRecords(invs);
        setLogs(lg);
        setMetrics(met);
        setErrorMessage(null);
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMessage(
            err instanceof ApiError ? err.message : CONNECTION_ERROR_HINT
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsInitialLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleRunWeek = useCallback(async () => {
    setIsRunningBatch(true);
    setErrorMessage(null);
    setStatusBanner(null);
    try {
      const res = await runWeekBatch({
        weekly_budget_cap: weeklyBudgetCap,
        cash_balance: cashBalance,
        cash_safety_threshold: cashSafetyThreshold,
        hold_on_cash_floor: holdOnCashFloor,
      });
      setRecords(res.records);
      setMetrics(res.metrics);
      setLogs(res.logs);
      setQueueFilter("ALL");
      const firstAlert = pickDefaultRecord(res.records);
      if (firstAlert) setSelectedRecordId(firstAlert.record_id);
      setStatusBanner(
        `Checked ${res.records.length} bills: ${res.metrics.auto_paid_count} paid, ${res.metrics.pending_owner_approval} waiting for your approval.`
      );
    } catch (err) {
      setErrorMessage(getErrorMessage(err, "Failed to check weekly bills."));
    } finally {
      setIsRunningBatch(false);
    }
  }, [weeklyBudgetCap, cashBalance, cashSafetyThreshold, holdOnCashFloor]);

  const handleDecision = useCallback(
    async (invoiceId: string, approved: boolean, note?: string) => {
      setSubmittingInvoiceId(invoiceId);
      setErrorMessage(null);
      setStatusBanner(null);
      try {
        const updated = await submitOwnerDecision(invoiceId, {
          approved,
          note,
        });
        const [freshLogs, freshMetrics, freshInvoices] = await Promise.all([
          fetchLogs(),
          fetchMetrics(),
          fetchInvoices(),
        ]);
        setRecords(freshInvoices);
        setLogs(freshLogs);
        setMetrics(freshMetrics);
        const nextPending = freshInvoices.find(
          (r) => r.status === "pending_approval"
        );
        setSelectedRecordId(
          nextPending ? nextPending.record_id : updated.record_id
        );
        setStatusBanner(
          approved
            ? `Approved ${updated.invoice.invoice_id} (${updated.payment_receipt?.transaction_id ?? "test mode"}).`
            : `Rejected ${updated.invoice.invoice_id}. No payment sent.`
        );
      } catch (err) {
        setErrorMessage(getErrorMessage(err, "Failed to save decision."));
      } finally {
        setSubmittingInvoiceId(null);
      }
    },
    []
  );

  const handleExportCsv = useCallback(async () => {
    setIsExportingCsv(true);
    setErrorMessage(null);
    try {
      await downloadLogsCsv();
    } catch (err) {
      setErrorMessage(getErrorMessage(err, "CSV export failed."));
    } finally {
      setIsExportingCsv(false);
    }
  }, []);

  const handleLiveEvaluated = useCallback((res: EvaluateInvoiceResponse) => {
    setRecords((prev) => [...prev, res.record]);
    setLogs(res.logs);
    setMetrics(res.metrics);
    setQueueFilter("ALL");
    setSelectedRecordId(res.record.record_id);
    setShowScanBill(false);
    setStatusBanner(
      `Checked ${res.record.invoice.invoice_id} → ${res.record.decision.action}.`
    );
  }, []);

  const handleSelectRecord = useCallback((recordId: number) => {
    setSelectedRecordId(recordId);
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      requestAnimationFrame(() => {
        reviewSectionRef.current?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      });
    }
  }, []);

  const handleFocusPending = useCallback(() => {
    setQueueFilter("NEEDS_REVIEW");
    const firstPending = pickDefaultRecord(records);
    if (firstPending) {
      setSelectedRecordId(firstPending.record_id);
    }
    queueSectionRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  }, [records]);

  const handleResetDefaults = useCallback(() => {
    setWeeklyBudgetCap(DEFAULT_BUDGET_CAP);
    setCashBalance(DEFAULT_CASH_BALANCE);
    setCashSafetyThreshold(DEFAULT_CASH_THRESHOLD);
    setHoldOnCashFloor(false);
  }, []);

  const activeCash = metrics?.cash_balance ?? cashBalance;
  const activeThreshold =
    metrics?.cash_safety_threshold ?? cashSafetyThreshold;

  return (
    <ErrorBoundary>
      <div className="min-h-screen text-[var(--ink-primary)]">
        <LedgerHeader
          health={health}
          metrics={metrics}
          isInitialLoading={isInitialLoading}
          hasBatchRun={records.length > 0}
          isRunningBatch={isRunningBatch}
          isExportingCsv={isExportingCsv}
          hasLogs={logs.length > 0}
          showLimits={showLimits}
          showScanBill={showScanBill}
          scanTriggerRef={scanTriggerRef}
          weeklyBudgetCap={weeklyBudgetCap}
          cashBalance={cashBalance}
          cashSafetyThreshold={cashSafetyThreshold}
          holdOnCashFloor={holdOnCashFloor}
          onToggleLimits={() => setShowLimits((v) => !v)}
          onToggleScanBill={() => setShowScanBill((v) => !v)}
          onExportCsv={() => void handleExportCsv()}
          onRunWeek={() => void handleRunWeek()}
          onFocusPending={handleFocusPending}
          onChangeBudgetCap={setWeeklyBudgetCap}
          onChangeCashBalance={setCashBalance}
          onChangeCashThreshold={setCashSafetyThreshold}
          onChangeHoldOnCashFloor={setHoldOnCashFloor}
          onResetDefaults={handleResetDefaults}
        />

        <main className="mx-auto max-w-7xl space-y-5 px-4 py-5 sm:px-6">
          {errorMessage && (
            <div
              role="alert"
              className="flex items-center justify-between gap-3 rounded-2xl border border-rose-200 bg-rose-50/90 px-4 py-3 text-[13px] text-rose-900 backdrop-blur-sm"
            >
              <span className="flex items-center gap-2">
                <AlertTriangle
                  className="h-4 w-4 shrink-0"
                  aria-hidden="true"
                />
                {errorMessage}
              </span>
              <button
                type="button"
                onClick={() => setErrorMessage(null)}
                className="shrink-0 font-semibold underline"
              >
                Dismiss
              </button>
            </div>
          )}

          <AnimatePresence>
            {statusBanner && (
              <motion.div
                key="status-banner"
                role="status"
                initial={safeBanner.initial}
                animate={safeBanner.animate}
                exit={safeBanner.exit}
                transition={springs.gentle}
                className="liquid-glass flex items-center justify-between gap-3 rounded-2xl px-4 py-3 text-[13px] font-medium text-[var(--ink-primary)]"
              >
                <span>{statusBanner}</span>
                <button
                  type="button"
                  onClick={() => setStatusBanner(null)}
                  aria-label="Dismiss status message"
                  className="rounded-lg p-1 text-[var(--ink-secondary)] transition-colors hover:bg-white/70 hover:text-[var(--ink-primary)]"
                >
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </motion.div>
            )}
          </AnimatePresence>

          {/* Master-Detail Workspace (Zero Layout Shift) */}
          <div className="grid items-start gap-5 lg:grid-cols-12">
            <div ref={queueSectionRef} className="min-w-0 lg:col-span-7">
              <BillsListCard
                records={records}
                logs={logs}
                suppliersById={suppliersById}
                isInitialLoading={isInitialLoading}
                isRunningBatch={isRunningBatch}
                hasBatchRun={records.length > 0}
                filter={queueFilter}
                onFilterChange={setQueueFilter}
                selectedRecordId={selectedRecord?.record_id ?? null}
                selectedLang={selectedLang}
                onSelectLang={setSelectedLang}
                onSelectRecord={handleSelectRecord}
                onRunWeek={() => void handleRunWeek()}
                onOpenScanBill={() => setShowScanBill(true)}
              />
            </div>

            <div
              ref={reviewSectionRef}
              className="min-w-0 scroll-mt-20 lg:col-span-5"
            >
              <BillReviewCard
                record={selectedRecord}
                supplier={
                  selectedRecord
                    ? suppliersById[selectedRecord.invoice.supplier_id]
                    : undefined
                }
                isInitialLoading={isInitialLoading}
                cashBalance={activeCash}
                cashSafetyThreshold={activeThreshold}
                selectedLang={selectedLang}
                onSelectLang={setSelectedLang}
                submittingInvoiceId={submittingInvoiceId}
                onDecision={handleDecision}
              />
            </div>
          </div>

          <BottomToolsStrip
            topology={topology}
            suppliers={suppliers}
            purchaseOrders={purchaseOrders}
          />
        </main>

        <AnimatePresence>
          {showScanBill && (
            <ScanBillDrawer
              key="scan-bill-drawer"
              suppliers={suppliers}
              purchaseOrders={purchaseOrders}
              onClose={() => setShowScanBill(false)}
              onEvaluated={handleLiveEvaluated}
            />
          )}
        </AnimatePresence>
      </div>
    </ErrorBoundary>
  );
}
