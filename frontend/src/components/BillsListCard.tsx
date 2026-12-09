"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ChevronRight,
  FileCheck2,
  Play,
  Plus,
  ShieldCheck,
  Square,
  Volume2,
} from "lucide-react";
import { motion } from "motion/react";
import { motionTokens, springs } from "@/lib/motion-tokens";
import { useSafeMotion } from "@/hooks/use-reduced-motion";
import {
  translateVoiceAlert,
  type LanguageCode,
  type PaymentLogEntry,
  type ProcessedInvoiceRecord,
  type Supplier,
} from "@/lib/api";
import { formatInr, getActionMeta, LANGUAGE_META } from "@/lib/format";
import { useVoicePlayback } from "@/lib/useVoicePlayback";
import { getAlertCacheKey, getEffectiveAction } from "@/lib/voiceTemplates";
import { ShimmerSkeleton } from "@/components/motion/MotionPrimitives";
import {
  SegmentedControl,
  type SegmentedOption,
} from "@/components/ui/SegmentedControl";

export type QueueFilter = "ALL" | "NEEDS_REVIEW" | "PAID" | "BLOCKED";

interface BillsListCardProps {
  records: ProcessedInvoiceRecord[];
  logs: PaymentLogEntry[];
  suppliersById: Record<string, Supplier>;
  isInitialLoading?: boolean;
  isRunningBatch?: boolean;
  hasBatchRun: boolean;
  filter: QueueFilter;
  onFilterChange: (filter: QueueFilter) => void;
  selectedRecordId: number | null;
  selectedLang: LanguageCode;
  onSelectLang: (lang: LanguageCode) => void;
  onSelectRecord: (recordId: number) => void;
  onRunWeek?: () => void;
  onOpenScanBill?: () => void;
}

const LANG_OPTIONS: readonly SegmentedOption<LanguageCode>[] = [
  { id: "en", label: LANGUAGE_META.en.nativeLabel },
  { id: "hi", label: LANGUAGE_META.hi.nativeLabel },
  { id: "mr", label: LANGUAGE_META.mr.nativeLabel },
];

function isPaidRecord(rec: ProcessedInvoiceRecord): boolean {
  return (
    rec.decision.action === "PAY" ||
    rec.owner_decision === "APPROVED_BY_OWNER"
  );
}

function isBlockedRecord(rec: ProcessedInvoiceRecord): boolean {
  return (
    rec.decision.action === "BLOCK_DUPLICATE" ||
    rec.owner_decision === "REJECTED_BY_OWNER"
  );
}

export function BillsListCard({
  records,
  logs,
  suppliersById,
  isInitialLoading = false,
  isRunningBatch = false,
  hasBatchRun,
  filter,
  onFilterChange,
  selectedRecordId,
  selectedLang,
  onSelectLang,
  onSelectRecord,
  onRunWeek,
  onOpenScanBill,
}: BillsListCardProps) {
  const [translations, setTranslations] = useState<Record<string, string>>({});
  const { speakingKey, speak } = useVoicePlayback();
  const safeRow = useSafeMotion(motionTokens.distance.sm);

  useEffect(() => {
    if (selectedLang === "en" || records.length === 0) return;
    const missing = records.filter(
      (rec) => !translations[getAlertCacheKey(selectedLang, rec)]
    );
    if (missing.length === 0) return;

    let cancelled = false;
    Promise.all(
      missing.map(async (rec) => {
        const supplier = suppliersById[rec.invoice.supplier_id];
        const resp = await translateVoiceAlert({
          target_language: selectedLang,
          action: getEffectiveAction(rec),
          invoice_id: rec.invoice.invoice_id,
          supplier_name: supplier?.name ?? rec.invoice.supplier_id,
          amount: rec.invoice.amount,
        });
        return {
          key: getAlertCacheKey(selectedLang, rec),
          text: resp.localized_text,
        };
      })
    )
      .then((items) => {
        if (cancelled) return;
        setTranslations((prev) => {
          const next = { ...prev };
          for (const item of items) next[item.key] = item.text;
          return next;
        });
      })
      .catch(() => {
        // Fallback silently to default English log if translation service fails
      });

    return () => {
      cancelled = true;
    };
  }, [records, selectedLang, suppliersById, translations]);

  const filterOptions = useMemo<SegmentedOption<QueueFilter>[]>(() => {
    let needsReview = 0;
    let paid = 0;
    let blocked = 0;
    for (const rec of records) {
      if (rec.status === "pending_approval") needsReview++;
      if (isPaidRecord(rec)) paid++;
      if (isBlockedRecord(rec)) blocked++;
    }
    return [
      { id: "ALL", label: "All", count: records.length },
      { id: "NEEDS_REVIEW", label: "Needs review", count: needsReview },
      { id: "PAID", label: "Paid", count: paid },
      { id: "BLOCKED", label: "Blocked", count: blocked },
    ];
  }, [records]);

  const filteredRecords = useMemo(() => {
    return records.filter((rec) => {
      if (filter === "ALL") return true;
      if (filter === "NEEDS_REVIEW") return rec.status === "pending_approval";
      if (filter === "PAID") return isPaidRecord(rec);
      return isBlockedRecord(rec);
    });
  }, [filter, records]);

  const latestLogByInvoiceAction = useMemo(() => {
    const map = new Map<string, PaymentLogEntry>();
    for (const entry of logs) {
      map.set(`${entry.invoice_id}:${entry.action}`, entry);
    }
    return map;
  }, [logs]);

  return (
    <section
      aria-labelledby="bills-queue-heading"
      className="liquid-glass min-w-0 overflow-hidden rounded-2xl"
    >
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] px-5 py-4">
        <div>
          <h2
            id="bills-queue-heading"
            className="text-[17px] font-semibold tracking-[-0.02em] text-[var(--ink-primary)] sm:text-[18px]"
          >
            This week&apos;s bills{" "}
            {hasBatchRun && (
              <span className="font-normal text-[var(--ink-secondary)] tabular-nums">
                ({records.length})
              </span>
            )}
          </h2>
          <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">
            {hasBatchRun
              ? "Select any bill to inspect bank verification, approve payouts, or listen in HI, MR, or EN."
              : "Run the weekly check or scan a bill to verify POs, bank details, and budgets."}
          </p>
        </div>

        <SegmentedControl
          options={LANG_OPTIONS}
          value={selectedLang}
          onChange={onSelectLang}
          ariaLabel="Summary language"
          layoutId="bills-lang-pill"
          size="sm"
        />
      </div>

      {/* Filter Strip (shown once bills exist) */}
      {hasBatchRun && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] bg-white/30 px-5 py-2.5">
          <SegmentedControl
            options={filterOptions}
            value={filter}
            onChange={onFilterChange}
            ariaLabel="Filter bills"
            layoutId="bills-filter-pill"
            size="md"
          />
        </div>
      )}

      {/* Body States */}
      {isInitialLoading ? (
        <div className="divide-y divide-[var(--border-hairline)]">
          {[0, 1, 2, 3].map((idx) => (
            <div key={idx} className="flex items-start justify-between gap-4 px-5 py-4">
              <div className="flex-1 space-y-2">
                <ShimmerSkeleton className="h-4 w-48" />
                <ShimmerSkeleton className="h-3.5 w-full max-w-md" />
              </div>
              <ShimmerSkeleton className="h-5 w-20" />
            </div>
          ))}
        </div>
      ) : !hasBatchRun ? (
        <div className="px-6 py-12 text-center sm:px-8">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-teal-500/10 text-[var(--accent-primary)]">
            <ShieldCheck className="h-6 w-6" aria-hidden="true" />
          </div>
          <h3 className="mt-3.5 text-[16px] font-semibold text-[var(--ink-primary)]">
            Ready to verify this week&apos;s supplier bills
          </h3>
          <p className="mx-auto mt-1.5 max-w-md text-[13px] leading-relaxed text-[var(--ink-secondary)]">
            KiranaPay checks every bill across 4 deterministic gates: duplicate blocking, PO 2-way amount matching, read-only master bank lock, and weekly budget guardrails.
          </p>

          <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
            {onRunWeek && (
              <button
                type="button"
                onClick={onRunWeek}
                disabled={isRunningBatch}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent-primary)] px-4 py-2 text-[13px] font-semibold text-white shadow-sm transition-colors hover:bg-[var(--accent-primary-hover)] disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
                {isRunningBatch ? "Checking bills..." : "Run week's bills"}
              </button>
            )}
            {onOpenScanBill && (
              <button
                type="button"
                onClick={onOpenScanBill}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-white/80 px-4 py-2 text-[13px] font-semibold text-[var(--ink-primary)] transition-colors hover:bg-white"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Scan or paste a bill
              </button>
            )}
          </div>

          <div className="mx-auto mt-6 grid max-w-lg grid-cols-1 gap-2 text-left text-[12px] text-[var(--ink-secondary)] sm:grid-cols-3">
            <div className="rounded-xl border border-[var(--border-hairline)] bg-white/45 px-3 py-2.5">
              <span className="block font-semibold text-[var(--ink-primary)]">1. PO &amp; Duplicate</span>
              Catches replays &amp; overbilling
            </div>
            <div className="rounded-xl border border-[var(--border-hairline)] bg-white/45 px-3 py-2.5">
              <span className="block font-semibold text-[var(--ink-primary)]">2. Bank Lock</span>
              Quarantines account changes
            </div>
            <div className="rounded-xl border border-[var(--border-hairline)] bg-white/45 px-3 py-2.5">
              <span className="block font-semibold text-[var(--ink-primary)]">3. Voice &amp; HITL</span>
              HI/MR/EN alerts before payout
            </div>
          </div>
        </div>
      ) : filteredRecords.length === 0 ? (
        <div className="px-6 py-12 text-center">
          <FileCheck2
            className="mx-auto h-7 w-7 text-[var(--ink-secondary)] opacity-60"
            aria-hidden="true"
          />
          <p className="mt-2 text-[14px] font-medium text-[var(--ink-primary)]">
            No bills in this category
          </p>
          <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
            Switch filters or view all {records.length} bills.
          </p>
          {filter !== "ALL" && (
            <button
              type="button"
              onClick={() => onFilterChange("ALL")}
              className="mt-3 rounded-lg border border-[var(--border-strong)] bg-white/80 px-3 py-1.5 text-[12px] font-semibold text-[var(--ink-primary)] hover:bg-white"
            >
              Show all bills
            </button>
          )}
        </div>
      ) : (
        <ul className="divide-y divide-[var(--border-hairline)]">
          {filteredRecords.map((rec) => {
            const supplier = suppliersById[rec.invoice.supplier_id];
            const supplierName = supplier?.name ?? rec.invoice.supplier_id;
            const effectiveAction = getEffectiveAction(rec);
            const meta = getActionMeta(effectiveAction);
            const isSelected = selectedRecordId === rec.record_id;
            const logEntry = latestLogByInvoiceAction.get(
              `${rec.invoice.invoice_id}:${effectiveAction}`
            );
            const translatedText =
              selectedLang === "en"
                ? undefined
                : translations[getAlertCacheKey(selectedLang, rec)];
            const summaryText =
              translatedText ??
              logEntry?.plain_language_message ??
              rec.decision.reason;

            return (
              <motion.li
                key={rec.record_id}
                initial={safeRow.initial}
                animate={safeRow.animate}
                transition={springs.gentle}
                className={`group flex items-start justify-between gap-3 border-l-[3px] px-4 py-3.5 transition-colors duration-150 ease-out sm:gap-4 sm:px-5 sm:py-4 ${
                  isSelected
                    ? "border-l-[var(--accent-primary)] bg-teal-50/55 ring-1 ring-inset ring-teal-600/10"
                    : "border-l-transparent hover:bg-white/55"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectRecord(rec.record_id)}
                  aria-current={isSelected ? "true" : undefined}
                  className="min-w-0 flex-1 text-left"
                >
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="max-w-full truncate text-[15px] font-semibold text-[var(--ink-primary)]">
                      {supplierName}
                    </span>
                    <span className="rounded-md bg-slate-900/5 px-1.5 py-0.5 text-[12px] font-medium text-[var(--ink-secondary)] tabular-nums">
                      {rec.invoice.invoice_id}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[12px] font-semibold ${meta.surfaceTintClass} ${meta.textClass}`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`}
                        aria-hidden="true"
                      />
                      {meta.shortLabel}
                    </span>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-[13px] leading-relaxed text-[var(--ink-secondary)]">
                    {summaryText}
                  </p>
                </button>

                <div className="flex shrink-0 flex-col items-end gap-1.5">
                  <div className="flex items-center gap-1">
                    <span className="text-[15px] font-bold text-[var(--ink-primary)] tabular-nums">
                      {formatInr(rec.invoice.amount)}
                    </span>
                    <ChevronRight
                      className={`h-4 w-4 transition-transform duration-150 ${
                        isSelected
                          ? "translate-x-0.5 text-[var(--accent-primary)]"
                          : "text-slate-400 opacity-0 group-hover:opacity-100"
                      }`}
                      aria-hidden="true"
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      void speak(
                        `bill-${rec.record_id}`,
                        summaryText,
                        selectedLang
                      )
                    }
                    aria-label={`Listen to ${rec.invoice.invoice_id} summary`}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-hairline)] bg-white/75 px-2 py-0.5 text-[12px] font-medium text-[var(--ink-secondary)] transition-colors duration-150 ease-out hover:bg-white hover:text-[var(--ink-primary)]"
                  >
                    {speakingKey === `bill-${rec.record_id}` ? (
                      <Square
                        className="h-3 w-3 fill-current text-[var(--accent-primary)]"
                        aria-hidden="true"
                      />
                    ) : (
                      <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    {speakingKey === `bill-${rec.record_id}`
                      ? "Stop"
                      : "Listen"}
                  </button>
                </div>
              </motion.li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
