"use client";

import { Download, Play, Plus, SlidersHorizontal } from "lucide-react";
import type { HealthStatus, MetricsSummary } from "@/lib/api";
import { formatInr } from "@/lib/format";

interface LedgerHeaderProps {
  health: HealthStatus | null;
  metrics: MetricsSummary | null;
  hasBatchRun: boolean;
  isRunningBatch: boolean;
  isExportingCsv: boolean;
  hasLogs: boolean;
  showLimits: boolean;
  showScanBill: boolean;
  weeklyBudgetCap: number;
  cashBalance: number;
  cashSafetyThreshold: number;
  holdOnCashFloor: boolean;
  onToggleLimits: () => void;
  onToggleScanBill: () => void;
  onExportCsv: () => void;
  onRunWeek: () => void;
  onChangeBudgetCap: (val: number) => void;
  onChangeCashBalance: (val: number) => void;
  onChangeCashThreshold: (val: number) => void;
  onChangeHoldOnCashFloor: (val: boolean) => void;
  onResetDefaults: () => void;
}

export function LedgerHeader({
  health,
  metrics,
  hasBatchRun,
  isRunningBatch,
  isExportingCsv,
  hasLogs,
  showLimits,
  showScanBill,
  weeklyBudgetCap,
  cashBalance,
  cashSafetyThreshold,
  holdOnCashFloor,
  onToggleLimits,
  onToggleScanBill,
  onExportCsv,
  onRunWeek,
  onChangeBudgetCap,
  onChangeCashBalance,
  onChangeCashThreshold,
  onChangeHoldOnCashFloor,
  onResetDefaults,
}: LedgerHeaderProps) {
  const activeCap = metrics?.weekly_budget_cap ?? weeklyBudgetCap;
  const activeSpent = metrics?.spent_this_week ?? 0;
  const activeRemaining = metrics?.remaining_budget ?? Math.max(0, activeCap - activeSpent);
  const activeCash = metrics?.cash_balance ?? cashBalance;
  const activeThreshold = metrics?.cash_safety_threshold ?? cashSafetyThreshold;
  const pendingCount = metrics?.pending_owner_approval ?? 0;
  const accuracy = metrics?.agent_accuracy_pct ?? 0;
  const manualAccuracy = metrics?.manual_baseline_accuracy_pct ?? 66.7;
  const fraudCaught = metrics?.fraud_and_duplicates_caught ?? 0;
  const budgetPct = activeCap > 0 ? Math.min(100, Math.round((activeSpent / activeCap) * 100)) : 0;

  return (
    <header>
      {/* Ink Top Navigation Bar */}
      <div className="bg-[var(--bg-ink)] text-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[var(--accent-primary)] text-[15px] font-bold text-white"
            >
              K
            </span>
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
              <h1 className="text-[22px] font-bold tracking-[-0.03em] text-white leading-none">
                KiranaPay
              </h1>
              <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-slate-300">
                <span
                  className={`h-2 w-2 rounded-full ${
                    health?.status === "ok" ? "bg-emerald-400" : "bg-amber-400"
                  }`}
                  aria-hidden="true"
                />
                {health?.status === "ok" ? "Test mode" : "Connecting"}
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onToggleLimits}
              aria-expanded={showLimits}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[13px] font-medium transition-colors duration-150 ease-out ${
                showLimits
                  ? "border-white/40 bg-white/15 text-white"
                  : "border-white/15 bg-transparent text-slate-200 hover:bg-white/10"
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              Limits
            </button>

            <button
              type="button"
              onClick={onExportCsv}
              disabled={!hasLogs || isExportingCsv}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-transparent px-3 py-1.5 text-[13px] font-medium text-slate-200 transition-colors duration-150 ease-out hover:bg-white/10 disabled:opacity-40"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              {isExportingCsv ? "Exporting..." : "Export CSV"}
            </button>

            <button
              type="button"
              onClick={onToggleScanBill}
              aria-expanded={showScanBill}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/25 bg-white/10 px-3 py-1.5 text-[13px] font-semibold text-white transition-colors duration-150 ease-out hover:bg-white/20"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Scan bill
            </button>

            <button
              type="button"
              onClick={onRunWeek}
              disabled={isRunningBatch}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-primary)] px-3.5 py-1.5 text-[13px] font-semibold text-white transition-colors duration-150 ease-out hover:bg-[var(--accent-primary-hover)] disabled:opacity-60"
            >
              <Play className="h-3 w-3 fill-current" aria-hidden="true" />
              {isRunningBatch ? "Checking..." : "Run week's bills"}
            </button>
          </div>
        </div>
      </div>

      {showLimits && (
        <div className="border-b border-[var(--border-hairline)] bg-[var(--bg-subtle)]">
          <div className="mx-auto flex max-w-6xl flex-wrap items-end gap-4 px-4 py-3.5 text-[13px] sm:px-6">
            <label className="flex flex-col gap-1">
              <span className="font-medium text-[var(--ink-secondary)]">Weekly budget (₹)</span>
              <input
                type="number"
                min={1000}
                step={500}
                value={weeklyBudgetCap}
                onChange={(e) => onChangeBudgetCap(Number(e.target.value) || 0)}
                className="w-36 rounded-lg border border-[var(--border-strong)] bg-white px-2.5 py-1.5 font-medium text-[var(--ink-primary)] tabular-nums"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-medium text-[var(--ink-secondary)]">Cash balance (₹)</span>
              <input
                type="number"
                min={0}
                step={500}
                value={cashBalance}
                onChange={(e) => onChangeCashBalance(Number(e.target.value) || 0)}
                className="w-36 rounded-lg border border-[var(--border-strong)] bg-white px-2.5 py-1.5 font-medium text-[var(--ink-primary)] tabular-nums"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-medium text-[var(--ink-secondary)]">Cash safety floor (₹)</span>
              <input
                type="number"
                min={0}
                step={500}
                value={cashSafetyThreshold}
                onChange={(e) => onChangeCashThreshold(Number(e.target.value) || 0)}
                className="w-36 rounded-lg border border-[var(--border-strong)] bg-white px-2.5 py-1.5 font-medium text-[var(--ink-primary)] tabular-nums"
              />
            </label>
            <label className="flex items-center gap-2 pb-1.5 text-[var(--ink-primary)]">
              <input
                type="checkbox"
                checked={holdOnCashFloor}
                onChange={(e) => onChangeHoldOnCashFloor(e.target.checked)}
                className="h-4 w-4 rounded border-[var(--border-strong)]"
              />
              <span>Hold bills below cash floor</span>
            </label>
            <button
              type="button"
              onClick={onResetDefaults}
              className="rounded-lg border border-[var(--border-strong)] bg-white px-3 py-1.5 font-medium text-[var(--ink-primary)] transition-colors duration-150 ease-out hover:bg-slate-50"
            >
              Reset
            </button>
          </div>
        </div>
      )}

      {/* Unified Merchant Register Strip */}
      <div className="mx-auto max-w-6xl px-4 pt-5 sm:px-6">
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-[var(--border-hairline)] lg:grid-cols-4">
          <div className="bg-[var(--bg-surface)] px-5 py-4">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
                Weekly budget
              </p>
              <span className="text-[13px] font-medium text-[var(--ink-secondary)] tabular-nums">
                {budgetPct}%
              </span>
            </div>
            <p className="mt-1 text-[18px] font-bold tracking-[-0.02em] text-[var(--ink-primary)] tabular-nums">
              {formatInr(activeSpent)}{" "}
              <span className="text-[13px] font-normal text-[var(--ink-secondary)]">
                / {formatInr(activeCap)}
              </span>
            </p>
            <progress
              aria-label="Weekly budget used"
              value={activeSpent}
              max={Math.max(activeCap, 1)}
              className="budget-progress mt-2 block h-1.5 w-full"
            />
            <p className="mt-1.5 text-[13px] font-medium text-emerald-800 tabular-nums">
              {formatInr(activeRemaining)} remaining
            </p>
          </div>

          <div className="bg-[var(--bg-surface)] px-5 py-4">
            <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
              Shop cash
            </p>
            <p className="mt-1 text-[18px] font-bold tracking-[-0.02em] text-[var(--ink-primary)] tabular-nums">
              {formatInr(activeCash)}
            </p>
            <p className="mt-3 text-[13px] text-[var(--ink-secondary)] tabular-nums">
              Safety floor {formatInr(activeThreshold)}
            </p>
          </div>

          <div className="bg-[var(--bg-surface)] px-5 py-4">
            <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
              Needs decision
            </p>
            <p
              className={`mt-1 text-[18px] font-bold tracking-[-0.02em] tabular-nums ${
                pendingCount > 0 ? "text-[var(--accent-danger)]" : "text-[var(--ink-primary)]"
              }`}
            >
              {hasBatchRun ? `${pendingCount} ${pendingCount === 1 ? "bill" : "bills"}` : "None yet"}
            </p>
            <p className="mt-3 text-[13px] text-[var(--ink-secondary)] tabular-nums">
              {hasBatchRun ? `${metrics?.auto_paid_count ?? 0} auto-paid` : "Awaiting weekly check"}
            </p>
          </div>

          <div className="bg-[var(--bg-surface)] px-5 py-4">
            <p className="text-[13px] font-medium text-[var(--ink-secondary)]">
              Accuracy vs manual
            </p>
            <p className="mt-1 text-[18px] font-bold tracking-[-0.02em] text-[var(--ink-primary)] tabular-nums">
              {hasBatchRun ? `${accuracy.toFixed(1)}%` : "—"}{" "}
              <span className="text-[13px] font-normal text-[var(--ink-secondary)]">
                vs {manualAccuracy.toFixed(1)}%
              </span>
            </p>
            <p className="mt-3 text-[13px] text-[var(--ink-secondary)] tabular-nums">
              {hasBatchRun
                ? `${fraudCaught} anomalies caught, ${(metrics?.rule_compliance_pct ?? 100).toFixed(0)}% compliant`
                : "Manual catches 1 anomaly"}
            </p>
          </div>
        </div>
      </div>
    </header>
  );
}
