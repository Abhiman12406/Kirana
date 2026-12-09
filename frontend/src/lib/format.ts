import type { LanguageCode, PolicyAction } from "@/lib/api";

export interface ActionStyleMeta {
  label: string;
  shortLabel: string;
  textClass: string;
  dotClass: string;
  cardBorderClass: string;
  surfaceTintClass: string;
}

const ACTION_META_MAP: Record<string, ActionStyleMeta> = {
  PAY: {
    label: "Paid",
    shortLabel: "Paid",
    textClass: "text-emerald-800",
    dotClass: "bg-emerald-600",
    cardBorderClass: "border-emerald-200",
    surfaceTintClass: "bg-emerald-50/40",
  },
  BLOCK_DUPLICATE: {
    label: "Duplicate blocked",
    shortLabel: "Duplicate",
    textClass: "text-rose-800",
    dotClass: "bg-rose-600",
    cardBorderClass: "border-rose-200",
    surfaceTintClass: "bg-rose-50/40",
  },
  FLAG_WRONG_AMOUNT: {
    label: "Amount mismatch",
    shortLabel: "In review",
    textClass: "text-amber-800",
    dotClass: "bg-amber-600",
    cardBorderClass: "border-amber-200",
    surfaceTintClass: "bg-amber-50/40",
  },
  QUARANTINE_BANK_CHANGE: {
    label: "Bank changed",
    shortLabel: "Bank alert",
    textClass: "text-rose-800",
    dotClass: "bg-rose-600",
    cardBorderClass: "border-rose-300",
    surfaceTintClass: "bg-rose-50/40",
  },
  HOLD_BUDGET_LIMIT: {
    label: "Budget hold",
    shortLabel: "Budget hold",
    textClass: "text-amber-900",
    dotClass: "bg-amber-600",
    cardBorderClass: "border-amber-200",
    surfaceTintClass: "bg-amber-50/40",
  },
  APPROVED_BY_OWNER: {
    label: "Approved & paid",
    shortLabel: "Approved",
    textClass: "text-emerald-800",
    dotClass: "bg-emerald-600",
    cardBorderClass: "border-emerald-200",
    surfaceTintClass: "bg-emerald-50/40",
  },
  REJECTED_BY_OWNER: {
    label: "Rejected",
    shortLabel: "Rejected",
    textClass: "text-slate-600",
    dotClass: "bg-slate-400",
    cardBorderClass: "border-slate-200",
    surfaceTintClass: "bg-slate-50",
  },
};

export function getActionMeta(action: PolicyAction | string): ActionStyleMeta {
  return (
    ACTION_META_MAP[action] ?? {
      label: action,
      shortLabel: action,
      textClass: "text-slate-700",
      dotClass: "bg-slate-400",
      cardBorderClass: "border-slate-200",
      surfaceTintClass: "bg-white",
    }
  );
}

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatInr(amount: number): string {
  return inrFormatter.format(amount);
}

export const LANGUAGE_META: Record<
  LanguageCode,
  { code: LanguageCode; label: string; nativeLabel: string }
> = {
  en: { code: "en", label: "English", nativeLabel: "EN" },
  hi: { code: "hi", label: "Hindi", nativeLabel: "हिंदी" },
  mr: { code: "mr", label: "Marathi", nativeLabel: "मराठी" },
};

const SPEECH_LOCALES: Record<LanguageCode, string> = {
  hi: "hi-IN",
  mr: "mr-IN",
  en: "en-IN",
};

export function getSpeechLocale(lang: LanguageCode): string {
  return SPEECH_LOCALES[lang];
}

export function getErrorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}
