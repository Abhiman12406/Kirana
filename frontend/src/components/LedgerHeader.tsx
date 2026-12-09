"use client";

import { ArrowUpRight, Download, Play, Plus, SlidersHorizontal } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import type { HealthStatus, MetricsSummary } from "@/lib/api";
import { formatInr } from "@/lib/format";
import { motionTokens, springs } from "@/lib/motion-tokens";
import { useSafeMotion } from "@/hooks/use-reduced-motion";
import {
  AnimatedInrCounter,
  ProgressRing,
  PulseStatusDot,
  ShimmerSkeleton,
} from "@/components/motion/MotionPrimitives";

interface LedgerHeaderProps {
  health: HealthStatus | null;
  metrics: MetricsSummary | null;
  isInitialLoading?: boolean;
  hasBatchRun: boolean;
  isRunningBatch: boolean;
  isExportingCsv: boolean;
  hasLogs: boolean;
  showLimits: boolean;
  showScanBill: boolean;
  scanTriggerRef?: React.RefObject<HTMLButtonElement | null>;
  weeklyBudgetCap: number;
  cashBalance: number;
  cashSafetyThreshold: number;
  holdOnCashFloor: boolean;
  onToggleLimits: () => void;
  onToggleScanBill: () => void;
  onExportCsv: () => void;
  onRunWeek: () => void;
  onFocusPending?: () => void;
  onChangeBudgetCap: (val: number) => void;
  onChangeCashBalance: (val: number) => void;
  onChangeCashThreshold: (val: number) => void;
  onChangeHoldOnCashFloor: (val: boolean) => void;
  onResetDefaults: () => void;
}

export function LedgerHeader({
  health,
  metrics,
  isInitialLoading = false,
  hasBatchRun,
  isRunningBatch,
  isExportingCsv,
  hasLogs,
  showLimits,
  showScanBill,
  scanTriggerRef,
  weeklyBudgetCap,
  cashBalance,
  cashSafetyThreshold,
  holdOnCashFloor,
  onToggleLimits,
  onToggleScanBill,
  onExportCsv,
  onRunWeek,
  onFocusPending,
  onChangeBudgetCap,
  onChangeCashBalance,
  onChangeCashThreshold,
  onChangeHoldOnCashFloor,
  onResetDefaults,
}: LedgerHeaderProps) {
  const activeCap = metrics?.weekly_budget_cap ?? weeklyBudgetCap;
  const activeSpent = metrics?.spent_this_week ?? 0;
  const activeRemaining =
    metrics?.remaining_budget ?? Math.max(0, activeCap - activeSpent);
  const activeCash = metrics?.cash_balance ?? cashBalance;
  const activeThreshold =
    metrics?.cash_safety_threshold ?? cashSafetyThreshold;
  const pendingCount = metrics?.pending_owner_approval ?? 0;
  const accuracy = metrics?.agent_accuracy_pct ?? 0;
  const manualAccuracy = metrics?.manual_baseline_accuracy_pct ?? 66.7;
  const accuracyDelta = accuracy - manualAccuracy;
  const fraudCaught = metrics?.fraud_and_duplicates_caught ?? 0;
  const budgetPct =
    activeCap > 0
      ? Math.min(100, Math.round((activeSpent / activeCap) * 100))
      : 0;
  const isCashHealthy = activeCash >= activeThreshold;
  const safeLimits = useSafeMotion(motionTokens.distance.sm);

  return (
    <header>
      {/* Liquid Glass Top Navigation Bar */}
      <div className="sticky top-0 z-30 liquid-glass-dark text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2.5 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--accent-primary)] text-[15px] font-bold text-white shadow-sm"
            >
              K
            </span>
            <div className="flex flex-col">
              <div className="flex items-center gap-2.5">
                <h1 className="text-[19px] font-bold tracking-[-0.03em] text-white leading-none sm:text-[21px]">
                  KiranaPay
                </h1>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/10 px-2 py-0.5 text-[11px] font-medium text-slate-200">
                  <PulseStatusDot active={health?.status === "ok"} />
                  {health?.status === "ok" ? "Test mode" : "Connecting"}
                </span>
              </div>
              <p className="mt-0.5 hidden text-[12px] text-slate-300 md:block">
                Supplier invoice verification, fraud guardrails &amp; owner approvals
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
            <button
              type="button"
              onClick={onToggleLimits}
              aria-expanded={showLimits}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150 ease-out sm:px-3 ${
                showLimits
                  ? "border-white/40 bg-white/20 text-white"
                  : "border-white/15 bg-transparent text-slate-200 hover:bg-white/10"
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Limits</span>
            </button>

            <button
              type="button"
              onClick={onExportCsv}
              disabled={!hasLogs || isExportingCsv}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-transparent px-2.5 py-1.5 text-[13px] font-medium text-slate-200 transition-colors duration-150 ease-out hover:bg-white/10 disabled:opacity-40 sm:px-3"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="sm:hidden">CSV</span>
              <span className="hidden sm:inline">
                {isExportingCsv ? "Exporting..." : "Export CSV"}
              </span>
            </button>

            <motion.button
              ref={scanTriggerRef}
              type="button"
              onClick={onToggleScanBill}
              aria-expanded={showScanBill}
              whileHover={{ scale: motionTokens.scale.hover }}
              whileTap={{ scale: motionTokens.scale.press }}
              transition={springs.snappy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/25 bg-white/10 px-2.5 py-1.5 text-[13px] font-semibold text-white transition-colors duration-150 ease-out hover:bg-white/20 sm:px-3"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Scan bill</span>
            </motion.button>

            <motion.button
              type="button"
              onClick={onRunWeek}
              disabled={isRunningBatch}
              whileHover={
                isRunningBatch ? undefined : { scale: motionTokens.scale.hover }
              }
              whileTap={
                isRunningBatch ? undefined : { scale: motionTokens.scale.press }
              }
              transition={springs.snappy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-primary)] px-3 py-1.5 text-[13px] font-semibold text-white shadow-sm transition-colors duration-150 ease-out hover:bg-[var(--accent-primary-hover)] disabled:opacity-60 sm:px-3.5"
            >
              <Play className="h-3 w-3 fill-current" aria-hidden="true" />
              <span>{isRunningBatch ? "Checking..." : "Run week's bills"}</span>
            </motion.button>
          </div>
        </div>
      </div>

      {/* Collapsible Budget & Cash Limits Panel */}
      <AnimatePresence>
        {showLimits && (
          <motion.div
            key="limits-drawer"
            initial={safeLimits.initial}
            animate={safeLimits.animate}
            exit={safeLimits.exit}
            transition={springs.gentle}
            onKeyDown={(e) => {
              if (e.key === "Escape") onToggleLimits();
            }}
            className="mx-auto max-w-7xl px-4 pt-4 sm:px-6"
          >
            <div className="liquid-glass rounded-2xl p-4 sm:px-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-2.5">
                <div>
                  <h2 className="text-[14px] font-semibold text-[var(--ink-primary)]">
                    Guardrail limits for next batch run
                  </h2>
                  <p className="text-[12px] text-[var(--ink-secondary)]">
                    Adjust weekly cap and cash floor before clicking Run week&apos;s bills.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={onResetDefaults}
                    className="rounded-lg border border-[var(--border-strong)] bg-white/80 px-2.5 py-1 text-[12px] font-medium text-[var(--ink-primary)] transition-colors duration-150 hover:bg-white"
                  >
                    Reset defaults
                  </button>
                  <button
                    type="button"
                    onClick={onToggleLimits}
                    className="rounded-lg bg-[var(--bg-ink)] px-2.5 py-1 text-[12px] font-semibold text-white transition-opacity hover:opacity-90"
                  >
                    Done
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 text-[13px] sm:grid-cols-2 lg:grid-cols-12 lg:items-end">
                <label className="flex flex-col gap-1 lg:col-span-3">
                  <span className="font-medium text-[var(--ink-secondary)]">
                    Weekly budget (₹)
                  </span>
                  <input
                    type="number"
                    min={1000}
                    step={500}
                    value={weeklyBudgetCap}
                    onChange={(e) =>
                      onChangeBudgetCap(Number(e.target.value) || 0)
                    }
                    className="w-full rounded-lg border border-[var(--border-strong)] bg-white/90 px-3 py-1.5 font-medium text-[var(--ink-primary)] tabular-nums"
                  />
                </label>

                <label className="flex flex-col gap-1 lg:col-span-3">
                  <span className="font-medium text-[var(--ink-secondary)]">
                    Cash balance (₹)
                  </span>
                  <input
                    type="number"
                    min={0}
                    step={500}
                    value={cashBalance}
                    onChange={(e) =>
                      onChangeCashBalance(Number(e.target.value) || 0)
                    }
                    className="w-full rounded-lg border border-[var(--border-strong)] bg-white/90 px-3 py-1.5 font-medium text-[var(--ink-primary)] tabular-nums"
                  />
                </label>

                <label className="flex flex-col gap-1 lg:col-span-3">
                  <span className="font-medium text-[var(--ink-secondary)]">
                    Cash safety floor (₹)
                  </span>
                  <input
                    type="number"
                    min={0}
                    step={500}
                    value={cashSafetyThreshold}
                    onChange={(e) =>
                      onChangeCashThreshold(Number(e.target.value) || 0)
                    }
                    className="w-full rounded-lg border border-[var(--border-strong)] bg-white/90 px-3 py-1.5 font-medium text-[var(--ink-primary)] tabular-nums"
                  />
                </label>

                <label className="flex items-center gap-2.5 rounded-lg border border-[var(--border-hairline)] bg-white/60 px-3 py-2 text-[13px] text-[var(--ink-primary)] lg:col-span-3">
                  <input
                    type="checkbox"
                    checked={holdOnCashFloor}
                    onChange={(e) =>
                      onChangeHoldOnCashFloor(e.target.checked)
                    }
                    className="h-4 w-4 rounded border-[var(--border-strong)]"
                  />
                  <span className="font-medium">Hold bills below cash floor</span>
                </label>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Unified Merchant Register Strip */}
      <div className="mx-auto max-w-7xl px-4 pt-4 sm:px-6 sm:pt-5">
        {isInitialLoading ? (
          <div className="liquid-glass grid grid-cols-1 divide-y divide-[var(--border-hairline)] overflow-hidden rounded-2xl min-[480px]:grid-cols-2 min-[480px]:divide-x lg:grid-cols-4 lg:divide-y-0">
            {[0, 1, 2, 3].map((idx) => (
              <div key={idx} className="space-y-2.5 px-5 py-4">
                <ShimmerSkeleton className="h-4 w-24" />
                <ShimmerSkeleton className="h-6 w-32" />
                <ShimmerSkeleton className="h-3.5 w-28" />
              </div>
            ))}
          </div>
        ) : (
          <div className="liquid-glass grid grid-cols-1 divide-y divide-[var(--border-hairline)] overflow-hidden rounded-2xl min-[480px]:grid-cols-2 min-[480px]:divide-x lg:grid-cols-4 lg:divide-y-0">
            {/* KPI 1: Weekly Budget */}
            <div className="flex flex-col justify-between px-5 py-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
                    Weekly budget
                  </p>
                  <span className="rounded-full bg-slate-900/5 px-2 py-0.5 text-[11px] font-semibold text-[var(--ink-secondary)] tabular-nums">
                    {budgetPct}% used
                  </span>
                </div>
                <p className="mt-1.5 text-[19px] font-bold tracking-[-0.02em] text-[var(--ink-primary)] tabular-nums">
                  <AnimatedInrCounter value={activeSpent} />{" "}
                  <span className="text-[13px] font-normal text-[var(--ink-secondary)]">
                    / {formatInr(activeCap)}
                  </span>
                </p>
              </div>
              <div className="mt-2.5">
                <progress
                  aria-label="Weekly budget used"
                  value={activeSpent}
                  max={Math.max(activeCap, 1)}
                  className="budget-progress block h-1.5 w-full"
                />
                <p className="mt-1.5 text-[12px] font-medium text-emerald-800 tabular-nums">
                  {formatInr(activeRemaining)} remaining
                </p>
              </div>
            </div>

            {/* KPI 2: Shop Cash */}
            <div className="flex flex-col justify-between px-5 py-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
                    Shop cash
                  </p>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                      isCashHealthy
                        ? "bg-emerald-100/80 text-emerald-800"
                        : "bg-amber-100/90 text-amber-900"
                    }`}
                  >
                    {isCashHealthy ? "Healthy" : "Below floor"}
                  </span>
                </div>
                <p className="mt-1.5 text-[19px] font-bold tracking-[-0.02em] text-[var(--ink-primary)] tabular-nums">
                  <AnimatedInrCounter value={activeCash} />
                </p>
              </div>
              <p className="mt-3 text-[12px] text-[var(--ink-secondary)] tabular-nums">
                Safety floor {formatInr(activeThreshold)}
              </p>
            </div>

            {/* KPI 3: Needs Decision */}
            <div className="flex flex-col justify-between px-5 py-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
                    Needs decision
                  </p>
                  {hasBatchRun && pendingCount > 0 && onFocusPending && (
                    <button
                      type="button"
                      onClick={onFocusPending}
                      className="inline-flex items-center gap-0.5 rounded-full bg-rose-100/90 px-2 py-0.5 text-[11px] font-semibold text-rose-800 transition-colors hover:bg-rose-200/80"
                    >
                      Review now
                      <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                    </button>
                  )}
                </div>
                <p
                  className={`mt-1.5 text-[19px] font-bold tracking-[-0.02em] tabular-nums ${
                    pendingCount > 0
                      ? "text-[var(--accent-danger)]"
                      : "text-[var(--ink-primary)]"
                  }`}
                >
                  {hasBatchRun
                    ? `${pendingCount} ${pendingCount === 1 ? "bill" : "bills"}`
                    : "None yet"}
                </p>
              </div>
              <p className="mt-3 text-[12px] text-[var(--ink-secondary)] tabular-nums">
                {hasBatchRun
                  ? `${metrics?.auto_paid_count ?? 0} auto-paid · ${(metrics?.blocked_duplicates ?? 0) + (metrics?.held_budget_limit ?? 0)} blocked/held`
                  : "Awaiting weekly check"}
              </p>
            </div>

            {/* KPI 4: Accuracy vs Manual */}
            <div className="flex items-center justify-between gap-3 px-5 py-4">
              <div className="flex min-w-0 flex-1 flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
                      Agent accuracy
                    </p>
                    {hasBatchRun && (
                      <span className="rounded-full bg-emerald-100/80 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 tabular-nums">
                        {accuracyDelta >= 0 ? "+" : ""}
                        {accuracyDelta.toFixed(1)} pp
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 text-[19px] font-bold tracking-[-0.02em] text-[var(--ink-primary)] tabular-nums">
                    {hasBatchRun ? `${accuracy.toFixed(1)}%` : "—"}{" "}
                    <span className="text-[13px] font-normal text-[var(--ink-secondary)]">
                      vs {manualAccuracy.toFixed(1)}%
                    </span>
                  </p>
                </div>
                <p className="mt-3 text-[12px] text-[var(--ink-secondary)] tabular-nums">
                  {hasBatchRun
                    ? `${fraudCaught} anomalies caught · ${(metrics?.rule_compliance_pct ?? 100).toFixed(0)}% compliant`
                    : "Manual catches 1 anomaly"}
                </p>
              </div>
              <ProgressRing progress={hasBatchRun ? accuracy : 0} />
            </div>
          </div>
        )}
      </div>
    </header>
  );
}
