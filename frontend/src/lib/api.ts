/**
 * Typed API client for the KiranaPay Guard (RP-1) FastAPI backend.
 * Types mirror Pydantic models in app/models.py, app/db.py,
 * app/payment_sandbox.py, app/bhashini.py, and app/main.py.
 */

export type LanguageCode = "hi" | "mr" | "en";

export type InvoiceFormat = "typed_text" | "scan" | "photo";

export type PolicyAction =
  | "PAY"
  | "BLOCK_DUPLICATE"
  | "FLAG_WRONG_AMOUNT"
  | "QUARANTINE_BANK_CHANGE"
  | "HOLD_BUDGET_LIMIT";

export type OwnerDecision = "APPROVED_BY_OWNER" | "REJECTED_BY_OWNER";

export type PaymentMode = "stripe_test" | "mock_upi";

export type PaymentStatus = "captured" | "processed" | "failed";

export interface Supplier {
  supplier_id: string;
  name: string;
  language: LanguageCode;
  bank_account: string;
  upi_id: string;
  status: string;
}

export interface PurchaseOrder {
  po_id: string;
  supplier_id: string;
  expected_amount: number;
  items: string[];
  date: string;
}

export interface Invoice {
  invoice_id: string;
  po_id: string;
  supplier_id: string;
  language: LanguageCode;
  format: InvoiceFormat;
  raw_text: string;
  amount: number;
  bank_account: string;
  date: string;
  expected_outcome?: PolicyAction | null;
}

export interface PolicyDecision {
  invoice_id: string;
  action: PolicyAction;
  reason: string;
  requires_owner_approval: boolean;
  cash_flow_warning: boolean;
  cash_flow_warning_message?: string | null;
  matched_po_amount?: number | null;
  remaining_budget: number;
  projected_cash_balance: number;
}

export interface PaymentReceipt {
  invoice_id: string;
  supplier_id: string;
  amount: number;
  currency: string;
  transaction_id: string;
  mode: PaymentMode;
  status: PaymentStatus;
  upi_id?: string | null;
  message: string;
}

export interface ProcessedInvoiceRecord {
  record_id: number;
  invoice: Invoice;
  decision: PolicyDecision;
  status: string;
  owner_decision?: OwnerDecision | null;
  payment_receipt?: PaymentReceipt | null;
  session_id?: string | null;
  interrupt_id?: string | null;
  workflow_nodes?: string[];
  summary_provider?: string | null;
  localized_message?: string | null;
  risk_explanation?: string | null;
}

export interface PaymentLogEntry {
  id: number;
  invoice_id: string;
  supplier_id: string;
  action: string;
  amount: number;
  transaction_id?: string | null;
  payment_mode?: string | null;
  plain_language_message: string;
  language: LanguageCode;
  created_at: string;
}

export interface MetricsSummary {
  total_invoices: number;
  auto_paid_count: number;
  blocked_duplicates: number;
  flagged_wrong_amount: number;
  quarantined_bank_changes: number;
  held_budget_limit: number;
  pending_owner_approval: number;
  agent_accuracy_pct: number;
  rule_compliance_pct: number;
  fraud_and_duplicates_caught: number;
  manual_baseline_accuracy_pct: number;
  manual_baseline_fraud_caught: number;
  weekly_budget_cap: number;
  spent_this_week: number;
  remaining_budget: number;
  cash_balance: number;
  cash_safety_threshold: number;
  cash_flow_warning_active: boolean;
}

export interface HealthStatus {
  status: string;
  service: string;
  workflow?: string;
  model?: string;
  llm_configured?: boolean;
  resumable?: boolean;
  mode: string;
}

export interface TopologyNodeInfo {
  id: string;
  label: string;
  kind: string;
  description: string;
}

export interface TopologyEdgeInfo {
  source: string;
  target: string;
  condition?: string | null;
}

export interface AgentTopologyResponse {
  workflow_name: string;
  description: string;
  resumable: boolean;
  model: string;
  llm_configured: boolean;
  nodes: TopologyNodeInfo[];
  edges: TopologyEdgeInfo[];
  assistant_tools: string[];
}

export interface ChatToolCall {
  name: string;
  args: Record<string, unknown>;
  result: Record<string, unknown>;
}

export interface AgentChatResponse {
  session_id: string;
  reply: string;
  provider: string;
  model: string;
  tool_calls: ChatToolCall[];
}

export interface EvaluateInvoiceResponse {
  record: ProcessedInvoiceRecord;
  metrics: MetricsSummary;
  logs: PaymentLogEntry[];
}

export interface ParsedInvoiceExtraction {
  invoice_id?: string | null;
  po_id?: string | null;
  supplier_id?: string | null;
  supplier_name_detected?: string | null;
  language: LanguageCode;
  format: InvoiceFormat;
  raw_text: string;
  amount?: number | null;
  bank_account?: string | null;
  date?: string | null;
  parser_provider: "gemini_multimodal" | "deterministic_parser";
  confidence: number;
  warnings: string[];
}

export interface RunWeekRequest {
  weekly_budget_cap?: number;
  cash_balance?: number;
  cash_safety_threshold?: number;
  hold_on_cash_floor?: boolean;
}

export interface RunWeekResponse {
  records: ProcessedInvoiceRecord[];
  metrics: MetricsSummary;
  logs: PaymentLogEntry[];
}

export interface OwnerDecisionRequest {
  approved: boolean;
  note?: string | null;
}

export interface VoiceTranslateRequest {
  target_language: LanguageCode;
  text?: string | null;
  action?: PolicyAction | OwnerDecision | null;
  invoice_id?: string | null;
  supplier_name?: string | null;
  amount?: number | null;
}

export interface VoiceTranslateResponse {
  target_language: LanguageCode;
  localized_text: string;
  provider: "bhashini_api" | "local_template";
}

export interface VoiceSynthesizeRequest {
  text: string;
  target_language: LanguageCode;
  gender?: "female" | "male";
}

export interface VoiceSynthesizeResponse {
  target_language: LanguageCode;
  spoken_text: string;
  audio_base64?: string | null;
  mime_type: string;
  provider: "bhashini_api" | "browser_fallback";
  service_id?: string | null;
}

export interface VoiceTranscribeRequest {
  audio_base64: string;
  source_language: LanguageCode;
  audio_format?: "wav" | "webm" | "mp3" | "ogg";
}

export interface VoiceTranscribeResponse {
  source_language: LanguageCode;
  transcript: string;
  provider: "bhashini_api" | "browser_fallback";
  service_id?: string | null;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function isDirectApiMode(): boolean {
  return (
    process.env.NEXT_PUBLIC_DIRECT_API === "true" &&
    Boolean((process.env.NEXT_PUBLIC_API_BASE_URL ?? "").trim())
  );
}

export function getApiBaseUrl(): string {
  if (isDirectApiMode()) {
    const raw = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
    return raw.replace(/\/+$/, "");
  }
  return "/api/backend";
}

async function parseJsonResponse<T>(
  response: Response,
  fallbackPrefix: string
): Promise<T> {
  if (!response.ok) {
    let detail = `${fallbackPrefix} (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail.trim()) {
        detail = body.detail;
      }
    } catch {
      // Preserve fallback message if response body is not JSON
    }
    throw new ApiError(detail, response.status);
  }

  return (await response.json()) as T;
}

export function getApiHeaders(): Record<string, string> {
  if (!isDirectApiMode()) {
    return {};
  }
  const apiKey = (process.env.NEXT_PUBLIC_API_KEY ?? "").trim();
  return apiKey ? { "X-API-Key": apiKey } : {};
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const response = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...getApiHeaders(),
      ...init?.headers,
    },
    cache: "no-store",
  });

  return parseJsonResponse<T>(response, "Request failed");
}

export function fetchHealth(): Promise<HealthStatus> {
  return requestJson<HealthStatus>("/api/health");
}

export function fetchSuppliers(): Promise<Supplier[]> {
  return requestJson<Supplier[]>("/api/suppliers");
}

export function fetchPurchaseOrders(): Promise<PurchaseOrder[]> {
  return requestJson<PurchaseOrder[]>("/api/purchase-orders");
}

export function fetchAgentTopology(): Promise<AgentTopologyResponse> {
  return requestJson<AgentTopologyResponse>("/api/agent/topology");
}

export function runWeekBatch(payload?: RunWeekRequest): Promise<RunWeekResponse> {
  return requestJson<RunWeekResponse>("/api/run-week", {
    method: "POST",
    body: payload ? JSON.stringify(payload) : undefined,
  });
}

export function evaluateSingleInvoice(
  invoice: Invoice
): Promise<EvaluateInvoiceResponse> {
  return requestJson<EvaluateInvoiceResponse>("/api/invoices/evaluate", {
    method: "POST",
    body: JSON.stringify(invoice),
  });
}

export async function parseInvoiceDocument(params: {
  file?: File | null;
  rawText?: string;
  format?: InvoiceFormat;
}): Promise<ParsedInvoiceExtraction> {
  const formData = new FormData();
  if (params.file) {
    formData.append("file", params.file);
  }
  if (params.rawText && params.rawText.trim()) {
    formData.append("raw_text", params.rawText.trim());
  }
  if (params.format) {
    formData.append("format", params.format);
  }

  const response = await fetch(`${getApiBaseUrl()}/api/invoices/parse`, {
    method: "POST",
    headers: getApiHeaders(),
    body: formData,
    cache: "no-store",
  });

  return parseJsonResponse<ParsedInvoiceExtraction>(response, "Parse failed");
}

export function sendAgentChat(
  message: string,
  sessionId?: string
): Promise<AgentChatResponse> {
  return requestJson<AgentChatResponse>("/api/agent/chat", {
    method: "POST",
    body: JSON.stringify({ message, session_id: sessionId }),
  });
}

export function fetchInvoices(): Promise<ProcessedInvoiceRecord[]> {
  return requestJson<ProcessedInvoiceRecord[]>("/api/invoices");
}

export function submitOwnerDecision(
  invoiceId: string,
  payload: OwnerDecisionRequest
): Promise<ProcessedInvoiceRecord> {
  return requestJson<ProcessedInvoiceRecord>(
    `/api/invoices/${encodeURIComponent(invoiceId)}/decision`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function fetchLogs(): Promise<PaymentLogEntry[]> {
  return requestJson<PaymentLogEntry[]>("/api/logs");
}

export function fetchMetrics(): Promise<MetricsSummary> {
  return requestJson<MetricsSummary>("/api/metrics");
}

export function translateVoiceAlert(
  payload: VoiceTranslateRequest
): Promise<VoiceTranslateResponse> {
  return requestJson<VoiceTranslateResponse>("/api/voice/translate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function synthesizeVoiceAudio(
  payload: VoiceSynthesizeRequest
): Promise<VoiceSynthesizeResponse> {
  return requestJson<VoiceSynthesizeResponse>("/api/voice/speak", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function transcribeVoiceAudio(
  payload: VoiceTranscribeRequest
): Promise<VoiceTranscribeResponse> {
  return requestJson<VoiceTranscribeResponse>("/api/voice/transcribe", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getLogsExportUrl(): string {
  return `${getApiBaseUrl()}/api/logs/export`;
}

export async function downloadLogsCsv(): Promise<void> {
  const response = await fetch(getLogsExportUrl(), {
    headers: getApiHeaders(),
    cache: "no-store",
  });
  if (!response.ok) {
    throw new ApiError(`CSV export failed (${response.status})`, response.status);
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = "kiranapay_audit_log.csv";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}
