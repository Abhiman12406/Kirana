import type {
  LanguageCode,
  OwnerDecision,
  PolicyAction,
  ProcessedInvoiceRecord,
} from "@/lib/api";

const VOICE_TEMPLATES: Record<
  LanguageCode,
  Record<PolicyAction | OwnerDecision, string>
> = {
  en: {
    PAY: "Paid ₹{amount} to {supplier} for invoice {invoice_id}.",
    BLOCK_DUPLICATE:
      "Blocked duplicate invoice {invoice_id} from {supplier} (₹{amount}).",
    FLAG_WRONG_AMOUNT:
      "Flagged invoice {invoice_id} from {supplier}: amount ₹{amount} does not match PO. Please review.",
    QUARANTINE_BANK_CHANGE:
      "Alert! Invoice {invoice_id} from {supplier} requested a new bank account. Quarantined for your approval.",
    HOLD_BUDGET_LIMIT:
      "Held invoice {invoice_id} from {supplier} (₹{amount}): weekly budget limit reached.",
    APPROVED_BY_OWNER:
      "Approved and paid ₹{amount} to {supplier} for {invoice_id}.",
    REJECTED_BY_OWNER:
      "Rejected invoice {invoice_id} from {supplier}. No payment sent.",
  },
  hi: {
    PAY: "{supplier} को बिल {invoice_id} के लिए ₹{amount} का भुगतान कर दिया गया है।",
    BLOCK_DUPLICATE:
      "{supplier} का डुप्लिकेट बिल {invoice_id} (₹{amount}) रोक दिया गया है।",
    FLAG_WRONG_AMOUNT:
      "{supplier} के बिल {invoice_id} (₹{amount}) की राशि PO से मेल नहीं खाती। कृपया जांचें।",
    QUARANTINE_BANK_CHANGE:
      "सावधान! {supplier} के बिल {invoice_id} में नया बैंक खाता मांगा गया है। आपकी मंजूरी के लिए रोका गया है।",
    HOLD_BUDGET_LIMIT:
      "{supplier} का बिल {invoice_id} (₹{amount}) साप्ताहिक बजट सीमा के कारण रोका गया है।",
    APPROVED_BY_OWNER:
      "आपकी मंजूरी के बाद {supplier} को {invoice_id} के लिए ₹{amount} का भुगतान हो गया।",
    REJECTED_BY_OWNER:
      "बिल {invoice_id} ({supplier}) अस्वीकार कर दिया गया। कोई भुगतान नहीं हुआ।",
  },
  mr: {
    PAY: "{supplier} यांना पावती {invoice_id} साठी ₹{amount} चे पेमेंट केले आहे.",
    BLOCK_DUPLICATE:
      "{supplier} यांची डुप्लिकेट पावती {invoice_id} (₹{amount}) थांबवली आहे.",
    FLAG_WRONG_AMOUNT:
      "{supplier} यांच्या पावती {invoice_id} (₹{amount}) ची रक्कम PO शी जुळत नाही. कृपया तपासा.",
    QUARANTINE_BANK_CHANGE:
      "सावधान! {supplier} यांच्या पावती {invoice_id} मध्ये नवीन बँक खाते दिले आहे. तुमच्या मंजुरीसाठी थांबवले आहे.",
    HOLD_BUDGET_LIMIT:
      "{supplier} यांची पावती {invoice_id} (₹{amount}) साप्ताहिक बजेट मर्यादेमुळे थांबवली आहे.",
    APPROVED_BY_OWNER:
      "तुमच्या मंजुरीनंतर {supplier} यांना {invoice_id} साठी ₹{amount} पेमेंट केले.",
    REJECTED_BY_OWNER:
      "पावती {invoice_id} ({supplier}) नाकारली. कोणतेही पेमेंट केले नाही.",
  },
};

export function getEffectiveAction(
  record: ProcessedInvoiceRecord
): PolicyAction | OwnerDecision {
  return record.owner_decision ?? record.decision.action;
}

export function getAlertCacheKey(
  lang: LanguageCode,
  record: ProcessedInvoiceRecord
): string {
  return `${lang}:${record.record_id}:${record.status}`;
}

export function buildLocalVoiceSummary(params: {
  lang: LanguageCode;
  action: PolicyAction | OwnerDecision;
  invoiceId: string;
  supplierName: string;
  amount: number;
}): string {
  const formattedAmount = params.amount.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return VOICE_TEMPLATES[params.lang][params.action]
    .replace("{supplier}", params.supplierName)
    .replace("{invoice_id}", params.invoiceId)
    .replace("{amount}", formattedAmount);
}
