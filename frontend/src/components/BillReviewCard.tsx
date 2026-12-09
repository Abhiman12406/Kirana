"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Lock,
  ShieldAlert,
  Square,
  Volume2,
  Wallet,
  X,
} from "lucide-react";
import {
  translateVoiceAlert,
  type LanguageCode,
  type ProcessedInvoiceRecord,
  type Supplier,
} from "@/lib/api";
import { formatInr, getActionMeta, LANGUAGE_META } from "@/lib/format";
import { useVoicePlayback } from "@/lib/useVoicePlayback";
import {
  buildLocalVoiceSummary,
  getAlertCacheKey,
  getEffectiveAction,
} from "@/lib/voiceTemplates";

interface BillReviewCardProps {
  record: ProcessedInvoiceRecord | null;
  supplier?: Supplier;
  cashBalance: number;
  cashSafetyThreshold: number;
  selectedLang: LanguageCode;
  submittingInvoiceId: string | null;
  onDecision: (invoiceId: string, approved: boolean, note?: string) => Promise<void>;
}

export function BillReviewCard({
  record,
  supplier,
  cashBalance,
  cashSafetyThreshold,
  selectedLang,
  submittingInvoiceId,
  onDecision,
}: BillReviewCardProps) {
  const [notesByRecord, setNotesByRecord] = useState<Record<number, string>>({});
  const [langOverride, setLangOverride] = useState<{
    baseLang: LanguageCode;
    lang: LanguageCode;
  } | null>(null);
  const [translations, setTranslations] = useState<Record<string, string>>({});
  const fetchedKeysRef = useRef<Set<string>>(new Set());
  const { speakingKey, voiceError, speak, stop } = useVoicePlayback();

  const activeLang: LanguageCode =
    langOverride && langOverride.baseLang === selectedLang
      ? langOverride.lang
      : selectedLang;

  useEffect(() => {
    if (!record) return;
    const cacheKey = getAlertCacheKey(activeLang, record);
    if (fetchedKeysRef.current.has(cacheKey)) return;
    if (activeLang === record.invoice.language && record.localized_message) {
      return;
    }

    fetchedKeysRef.current.add(cacheKey);
    let cancelled = false;
    translateVoiceAlert({
      target_language: activeLang,
      action: getEffectiveAction(record),
      invoice_id: record.invoice.invoice_id,
      supplier_name: supplier?.name ?? record.invoice.supplier_id,
      amount: record.invoice.amount,
    })
      .then((resp) => {
        if (cancelled) return;
        setTranslations((prev) => ({
          ...prev,
          [cacheKey]: resp.localized_text,
        }));
      })
      .catch(() => {
        fetchedKeysRef.current.delete(cacheKey);
      });

    return () => {
      cancelled = true;
    };
  }, [activeLang, record, supplier]);

  if (!record) {
    return (
      <aside
        aria-labelledby="review-card-heading"
        className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-6 text-center"
      >
        <h2 id="review-card-heading" className="text-[18px] font-semibold tracking-[-0.02em] text-[var(--ink-primary)]">
          Bill review inspector
        </h2>
        <p className="mt-2 text-[13px] text-[var(--ink-secondary)]">
          Run your weekly bills or scan a new bill to inspect bank verification, PO match, and approve payouts here.
        </p>
      </aside>
    );
  }

  const isPending = record.status === "pending_approval";
  const isBankAlert = record.decision.action === "QUARANTINE_BANK_CHANGE";
  const isWrongAmount = record.decision.action === "FLAG_WRONG_AMOUNT";
  const effectiveAction = getEffectiveAction(record);
  const meta = getActionMeta(effectiveAction);
  const isSubmitting = submittingInvoiceId === record.invoice.invoice_id;
  const projectedCash = cashBalance - record.invoice.amount;
  const insufficientCash = isPending && projectedCash < 0;
  const breachesFloor = isPending && !insufficientCash && projectedCash < cashSafetyThreshold;

  const supplierName = supplier?.name ?? record.invoice.supplier_id;
  const cacheKey = getAlertCacheKey(activeLang, record);
  const fallbackSummary = buildLocalVoiceSummary({
    lang: activeLang,
    action: effectiveAction,
    invoiceId: record.invoice.invoice_id,
    supplierName,
    amount: record.invoice.amount,
  });
  const voiceSummaryText =
    translations[cacheKey] ??
    (activeLang === record.invoice.language && record.localized_message
      ? record.localized_message
      : fallbackSummary);
  const voiceKey = `review-${record.record_id}-${activeLang}`;
  const isSpeakingThisCard = speakingKey === voiceKey;
  const note = notesByRecord[record.record_id] ?? "";

  const handleToggleVoice = async () => {
    if (isSpeakingThisCard) {
      stop();
      return;
    }

    let textToSpeak = voiceSummaryText;
    if (
      !translations[cacheKey] &&
      !(activeLang === record.invoice.language && record.localized_message)
    ) {
      try {
        const resp = await translateVoiceAlert({
          target_language: activeLang,
          action: effectiveAction,
          invoice_id: record.invoice.invoice_id,
          supplier_name: supplierName,
          amount: record.invoice.amount,
        });
        textToSpeak = resp.localized_text;
        setTranslations((prev) => ({
          ...prev,
          [cacheKey]: resp.localized_text,
        }));
      } catch {
        // Use synchronous localized fallback template
      }
    }

    await speak(voiceKey, textToSpeak, activeLang);
  };

  return (
    <aside
      aria-labelledby="review-card-heading"
      data-testid={`approval-card-${record.invoice.invoice_id}`}
      className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5 lg:sticky lg:top-6"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 id="review-card-heading" className="text-[18px] font-semibold tracking-[-0.02em] text-[var(--ink-primary)]">
            Review {record.invoice.invoice_id}
          </h2>
          <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">
            {supplier ? supplier.name : record.invoice.supplier_id}
          </p>
        </div>
        <span className={`inline-flex items-center gap-1.5 text-[13px] font-semibold ${meta.textClass}`}>
          <span className={`h-2 w-2 rounded-full ${meta.dotClass}`} aria-hidden="true" />
          {meta.label}
        </span>
      </div>

      {/* Focal tabular amount */}
      <div className="mt-4 border-b border-[var(--border-hairline)] pb-4">
        <p className="text-[30px] font-bold tracking-[-0.03em] text-[var(--ink-primary)] tabular-nums leading-tight">
          {formatInr(record.invoice.amount)}
        </p>
        <p className="mt-1.5 text-[13px] leading-relaxed text-[var(--ink-secondary)]">{record.decision.reason}</p>
      </div>

      {/* Prominent 1-Tap Hindi/Marathi/English Voice Summary Bar */}
      <div
        data-testid="voice-summary-bar"
        className="mt-4 rounded-xl border border-teal-200/80 bg-teal-50/60 p-3.5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-teal-950">
            <Volume2 className="h-4 w-4 text-[var(--accent-primary)]" aria-hidden="true" />
            Listen in your language
          </span>
          <div
            className="inline-flex rounded-lg border border-teal-200 bg-white p-0.5"
            role="group"
            aria-label="Voice summary language"
          >
            {(["hi", "mr", "en"] as const).map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => setLangOverride({ baseLang: selectedLang, lang })}
                className={`rounded-md px-2 py-0.5 text-[12px] font-semibold transition-colors duration-150 ease-out ${
                  activeLang === lang
                    ? "bg-[var(--accent-primary)] text-white"
                    : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                }`}
              >
                {LANGUAGE_META[lang].nativeLabel}
              </button>
            ))}
          </div>
        </div>

        <p className="mt-2.5 rounded-lg border border-teal-200/70 bg-white px-3 py-2 text-[13px] leading-relaxed text-[var(--ink-primary)]">
          {voiceSummaryText}
        </p>

        <div className="mt-2.5 flex items-center justify-between gap-2">
          <span className="text-[12px] font-medium text-teal-900">
            {LANGUAGE_META[activeLang].label} voice summary · 1-tap playback
          </span>
          <button
            type="button"
            onClick={() => void handleToggleVoice()}
            aria-label={`Listen to ${record.invoice.invoice_id} in ${LANGUAGE_META[activeLang].label}`}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-primary)] px-3 py-1.5 text-[13px] font-semibold text-white transition-colors duration-150 ease-out hover:bg-[var(--accent-primary-hover)]"
          >
            {isSpeakingThisCard ? (
              <Square className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
            ) : (
              <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {isSpeakingThisCard ? "Stop" : `Listen (${LANGUAGE_META[activeLang].nativeLabel})`}
          </button>
        </div>
        {voiceError && (
          <p className="mt-1.5 text-[12px] text-rose-800" role="status">
            {voiceError}
          </p>
        )}
      </div>

      {/* Key-value details */}
      <dl className="mt-3 divide-y divide-[var(--border-hairline)] text-[13px]">
        <div className="flex items-center justify-between py-2.5">
          <dt className="text-[var(--ink-secondary)]">Purchase order</dt>
          <dd className="font-semibold text-[var(--ink-primary)] tabular-nums">{record.invoice.po_id}</dd>
        </div>
        <div className="flex items-center justify-between py-2.5">
          <dt className="text-[var(--ink-secondary)]">Invoice date</dt>
          <dd className="text-[var(--ink-primary)] tabular-nums">{record.invoice.date}</dd>
        </div>
        <div className="flex items-center justify-between py-2.5">
          <dt className="text-[var(--ink-secondary)]">Format &amp; language</dt>
          <dd className="text-[var(--ink-primary)]">
            {LANGUAGE_META[record.invoice.language].nativeLabel} · {record.invoice.format}
          </dd>
        </div>
        {isWrongAmount && record.decision.matched_po_amount != null && (
          <div className="flex items-center justify-between py-2.5">
            <dt className="font-medium text-amber-800">PO expected amount</dt>
            <dd className="font-semibold text-amber-900 tabular-nums">
              {formatInr(record.decision.matched_po_amount)}
            </dd>
          </div>
        )}
      </dl>

      {/* Bank verification side-by-side comparison (flat surface tint + hairline divider) */}
      {isBankAlert ? (
        <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50/70 p-3.5 text-[13px]">
          <div className="flex items-center justify-between pb-2.5 font-semibold text-rose-900">
            <span className="inline-flex items-center gap-1.5">
              <ShieldAlert className="h-4 w-4" aria-hidden="true" />
              Bank details changed
            </span>
            <span className="inline-flex items-center gap-1 text-[13px] font-medium text-emerald-800">
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
              Master locked
            </span>
          </div>
          <div className="grid grid-cols-1 gap-2.5 border-t border-rose-200/80 pt-2.5 sm:grid-cols-2">
            <div className="rounded-lg border border-emerald-200 bg-emerald-50/80 p-2.5">
              <span className="block text-[12px] font-semibold text-emerald-900">
                Verified Master Bank
              </span>
              <p className="mt-1 font-mono text-[12px] font-semibold text-emerald-950 tabular-nums break-all">
                {supplier?.bank_account ?? "Unknown"}
              </p>
            </div>
            <div className="rounded-lg border border-rose-200 bg-white/90 p-2.5">
              <span className="block text-[12px] font-semibold text-rose-900">
                Requested Invoice Bank
              </span>
              <p className="mt-1 font-mono text-[12px] font-semibold text-rose-950 tabular-nums break-all">
                {record.invoice.bank_account}
              </p>
            </div>
          </div>
        </div>
      ) : (
        <div className="mt-3 flex items-center justify-between rounded-lg bg-[var(--bg-subtle)] px-3.5 py-2.5 text-[13px]">
          <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)]">
            <Lock className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
            Verified bank
          </span>
          <span className="font-medium text-[var(--ink-primary)] tabular-nums">
            {supplier?.bank_account ?? record.invoice.bank_account}
          </span>
        </div>
      )}

      {/* Pre-payment cash-flow reminder */}
      {insufficientCash && (
        <div role="alert" className="mt-3 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-[13px] text-rose-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            <strong>Insufficient cash:</strong> Approving {formatInr(record.invoice.amount)} exceeds current balance ({formatInr(cashBalance)}).
          </span>
        </div>
      )}
      {breachesFloor && (
        <div role="status" className="mt-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-[13px] text-amber-950">
          <Wallet className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <span>
            <strong>Cash-flow reminder:</strong> Paying now lowers cash to {formatInr(projectedCash)} (below your {formatInr(cashSafetyThreshold)} safety floor).
          </span>
        </div>
      )}

      {/* Raw text snippet */}
      <div className="mt-3 rounded-lg bg-[var(--bg-subtle)] px-3.5 py-2.5 text-[13px] text-[var(--ink-secondary)] break-words">
        <span className="font-semibold text-[var(--ink-primary)]">Bill text: </span>
        {record.invoice.raw_text}
      </div>

      {/* Actions or Receipt */}
      {isPending ? (
        <div className="mt-4 space-y-3 border-t border-[var(--border-hairline)] pt-4">
          <input
            type="text"
            value={note}
            onChange={(e) =>
              setNotesByRecord((prev) => ({
                ...prev,
                [record.record_id]: e.target.value,
              }))
            }
            placeholder="Optional owner note (e.g., confirmed by phone)..."
            aria-label={`Owner note for ${record.invoice.invoice_id}`}
            disabled={isSubmitting}
            className="w-full rounded-lg border border-[var(--border-strong)] bg-white px-3 py-2 text-[13px] text-[var(--ink-primary)] placeholder:text-slate-400"
          />

          <div
            data-testid="test-mode-badge"
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-2 text-[12px]"
          >
            <span className="font-mono font-bold tracking-tight text-amber-950">
              [TEST MODE - Stripe Sandbox]
            </span>
            <span className="font-medium text-amber-900">
              Zero real money · mock_upi fallback
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => void onDecision(record.invoice.invoice_id, false, note.trim() || undefined)}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3 py-2 text-[13px] font-semibold text-rose-800 transition-colors duration-150 ease-out hover:bg-rose-50 disabled:opacity-50"
            >
              <X className="h-4 w-4" aria-hidden="true" />
              Reject
            </button>
            <button
              type="button"
              disabled={isSubmitting || insufficientCash}
              onClick={() => void onDecision(record.invoice.invoice_id, true, note.trim() || undefined)}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[var(--accent-primary)] px-3 py-2 text-[13px] font-semibold text-white transition-colors duration-150 ease-out hover:bg-[var(--accent-primary-hover)] disabled:opacity-50"
            >
              <Check className="h-4 w-4" aria-hidden="true" />
              {isSubmitting ? "Paying..." : "Approve & pay"}
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-hairline)] pt-3.5 text-[13px]">
          {record.payment_receipt ? (
            <span className="font-medium text-emerald-800 tabular-nums">
              {record.payment_receipt.mode} · {record.payment_receipt.transaction_id}
            </span>
          ) : (
            <span className="text-[var(--ink-secondary)]">No payout sent (₹0)</span>
          )}
          <span className="rounded-md bg-[var(--bg-subtle)] px-2 py-0.5 font-mono text-[12px] font-semibold text-[var(--ink-secondary)]">
            [TEST MODE - Stripe Sandbox]
          </span>
        </div>
      )}
    </aside>
  );
}
