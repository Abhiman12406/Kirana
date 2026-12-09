"use client";

import { useEffect, useState } from "react";
import { Square, Volume2 } from "lucide-react";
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

interface BillsListCardProps {
  records: ProcessedInvoiceRecord[];
  logs: PaymentLogEntry[];
  suppliersById: Record<string, Supplier>;
  hasBatchRun: boolean;
  selectedRecordId: number | null;
  selectedLang: LanguageCode;
  onSelectLang: (lang: LanguageCode) => void;
  onSelectRecord: (recordId: number) => void;
}

type QueueFilter = "ALL" | "NEEDS_REVIEW" | "PAID" | "BLOCKED";

const FILTERS: { id: QueueFilter; label: string }[] = [
  { id: "ALL", label: "All" },
  { id: "NEEDS_REVIEW", label: "Needs review" },
  { id: "PAID", label: "Paid" },
  { id: "BLOCKED", label: "Blocked" },
];

export function BillsListCard({
  records,
  logs,
  suppliersById,
  hasBatchRun,
  selectedRecordId,
  selectedLang,
  onSelectLang,
  onSelectRecord,
}: BillsListCardProps) {
  const [filter, setFilter] = useState<QueueFilter>("ALL");
  const [translations, setTranslations] = useState<Record<string, string>>({});
  const { speakingKey, speak } = useVoicePlayback();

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

  const filteredRecords = records.filter((rec) => {
    if (filter === "ALL") return true;
    if (filter === "NEEDS_REVIEW") return rec.status === "pending_approval";
    if (filter === "PAID") {
      return rec.decision.action === "PAY" || rec.owner_decision === "APPROVED_BY_OWNER";
    }
    return (
      rec.decision.action === "BLOCK_DUPLICATE" ||
      rec.owner_decision === "REJECTED_BY_OWNER"
    );
  });

  const latestLogByInvoiceAction = new Map<string, PaymentLogEntry>();
  for (const entry of logs) {
    latestLogByInvoiceAction.set(`${entry.invoice_id}:${entry.action}`, entry);
  }

  return (
    <section
      aria-labelledby="bills-queue-heading"
      className="min-w-0 overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] px-5 py-4">
        <div>
          <h2 id="bills-queue-heading" className="text-[18px] font-semibold tracking-[-0.02em] text-[var(--ink-primary)]">
            This week&apos;s bills ({records.length})
          </h2>
          <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">
            Select a bill to inspect details, approve payouts, or listen in HI, MR, or EN.
          </p>
        </div>

        {/* Connected language segmented control */}
        <div
          className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-0.5"
          role="group"
          aria-label="Summary language"
        >
          {(["en", "hi", "mr"] as const).map((lang) => (
            <button
              key={lang}
              type="button"
              onClick={() => onSelectLang(lang)}
              className={`rounded-md px-2.5 py-1 text-[13px] font-semibold transition-colors duration-150 ease-out ${
                selectedLang === lang
                  ? "bg-[var(--bg-ink)] text-white"
                  : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
              }`}
            >
              {LANGUAGE_META[lang].nativeLabel}
            </button>
          ))}
        </div>
      </div>

      {/* Connected filter segmented strip */}
      <div className="border-b border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-5 py-2.5">
        <div
          className="inline-flex flex-wrap rounded-lg border border-[var(--border-hairline)] bg-white p-0.5"
          role="group"
          aria-label="Filter bills"
        >
          {FILTERS.map((item) => {
            const active = filter === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setFilter(item.id)}
                className={`rounded-md px-3 py-1 text-[13px] font-medium transition-colors duration-150 ease-out ${
                  active
                    ? "bg-[var(--bg-ink)] text-white"
                    : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>
      </div>

      {!hasBatchRun ? (
        <div className="px-6 py-14 text-center">
          <p className="text-[15px] font-semibold text-[var(--ink-primary)]">No bills checked yet</p>
          <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
            Click <strong>Run week&apos;s bills</strong> in the top right to verify this week&apos;s supplier invoices.
          </p>
        </div>
      ) : filteredRecords.length === 0 ? (
        <div className="px-6 py-12 text-center text-[13px] text-[var(--ink-secondary)]">
          No bills match this filter.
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
              <li
                key={rec.record_id}
                className={`flex items-start justify-between gap-4 border-l-[3px] px-5 py-4 transition-colors duration-150 ease-out ${
                  isSelected
                    ? "border-l-[var(--accent-primary)] bg-[var(--bg-subtle)]"
                    : "border-l-transparent hover:bg-slate-50/70"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectRecord(rec.record_id)}
                  className="min-w-0 flex-1 text-left"
                >
                  <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
                    <span className="text-[15px] font-semibold text-[var(--ink-primary)] truncate">
                      {supplierName}
                    </span>
                    <span className="text-[13px] font-medium text-[var(--ink-secondary)] tabular-nums">
                      {rec.invoice.invoice_id}
                    </span>
                    <span className={`inline-flex items-center gap-1.5 text-[13px] font-semibold ${meta.textClass}`}>
                      <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} aria-hidden="true" />
                      {meta.shortLabel}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[13px] leading-relaxed text-[var(--ink-secondary)]">
                    {summaryText}
                  </p>
                </button>

                <div className="flex shrink-0 flex-col items-end gap-1.5">
                  <span className="text-[15px] font-bold text-[var(--ink-primary)] tabular-nums">
                    {formatInr(rec.invoice.amount)}
                  </span>
                  <button
                    type="button"
                    onClick={() => void speak(`bill-${rec.record_id}`, summaryText, selectedLang)}
                    aria-label={`Listen to ${rec.invoice.invoice_id} summary`}
                    className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[13px] font-medium text-[var(--ink-secondary)] transition-colors duration-150 ease-out hover:bg-white hover:text-[var(--ink-primary)]"
                  >
                    {speakingKey === `bill-${rec.record_id}` ? (
                      <Square className="h-3 w-3 fill-current text-[var(--accent-primary)]" aria-hidden="true" />
                    ) : (
                      <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    {speakingKey === `bill-${rec.record_id}` ? "Stop" : "Listen"}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
