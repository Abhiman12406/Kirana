"use client";

import { ChevronDown, Lock, MessageSquare } from "lucide-react";
import type { AgentTopologyResponse, PurchaseOrder, Supplier } from "@/lib/api";
import { formatInr, LANGUAGE_META } from "@/lib/format";
import { AssistantChatCard } from "@/components/AssistantChatCard";

interface BottomToolsStripProps {
  topology: AgentTopologyResponse | null;
  suppliers: Supplier[];
  purchaseOrders: PurchaseOrder[];
}

export function BottomToolsStrip({
  topology,
  suppliers,
  purchaseOrders,
}: BottomToolsStripProps) {
  return (
    <div className="space-y-3">
      <details className="group rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)]">
        <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3.5 text-[15px] font-semibold text-[var(--ink-primary)]">
          <span className="inline-flex items-center gap-2.5">
            <MessageSquare className="h-4 w-4 text-[var(--accent-primary)]" aria-hidden="true" />
            Ask assistant by voice or text (EN, हिंदी, मराठी)
          </span>
          <ChevronDown
            className="h-4 w-4 text-[var(--ink-secondary)] transition-transform duration-200 ease-out group-open:rotate-180"
            aria-hidden="true"
          />
        </summary>
        <div className="border-t border-[var(--border-hairline)]">
          <AssistantChatCard topology={topology} />
        </div>
      </details>

      <details className="group rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)]">
        <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3.5 text-[15px] font-semibold text-[var(--ink-primary)]">
          <span className="inline-flex items-center gap-2.5">
            <Lock className="h-4 w-4 text-emerald-700" aria-hidden="true" />
            Verified suppliers ({suppliers.length}) &amp; purchase orders ({purchaseOrders.length})
          </span>
          <ChevronDown
            className="h-4 w-4 text-[var(--ink-secondary)] transition-transform duration-200 ease-out group-open:rotate-180"
            aria-hidden="true"
          />
        </summary>
        <div className="grid gap-6 border-t border-[var(--border-hairline)] p-5 text-[13px] lg:grid-cols-2">
          <div className="overflow-x-auto">
            <h3 className="mb-2.5 text-[15px] font-semibold text-[var(--ink-primary)]">Verified supplier master (read-only)</h3>
            <table className="w-full text-left">
              <thead className="border-b border-[var(--border-hairline)] text-[13px] font-medium text-[var(--ink-secondary)]">
                <tr>
                  <th className="py-2 pr-3 font-medium">Supplier</th>
                  <th className="py-2 pr-3 font-medium">Bank account</th>
                  <th className="py-2 font-medium">Language</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)]">
                {suppliers.map((s) => (
                  <tr key={s.supplier_id}>
                    <td className="py-2.5 pr-3 font-medium text-[var(--ink-primary)]">
                      {s.name}{" "}
                      <span className="text-[13px] font-normal text-[var(--ink-secondary)] tabular-nums">
                        ({s.supplier_id})
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 text-[13px] text-[var(--ink-secondary)] tabular-nums">
                      {s.bank_account}
                    </td>
                    <td className="py-2.5">{LANGUAGE_META[s.language].nativeLabel}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="overflow-x-auto">
            <h3 className="mb-2.5 text-[15px] font-semibold text-[var(--ink-primary)]">Purchase orders</h3>
            <table className="w-full text-left">
              <thead className="border-b border-[var(--border-hairline)] text-[13px] font-medium text-[var(--ink-secondary)]">
                <tr>
                  <th className="py-2 pr-3 font-medium">PO ID</th>
                  <th className="py-2 pr-3 font-medium">Items</th>
                  <th className="py-2 text-right font-medium">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)]">
                {purchaseOrders.map((po) => (
                  <tr key={po.po_id}>
                    <td className="py-2.5 pr-3 font-semibold text-[var(--ink-primary)] tabular-nums">{po.po_id}</td>
                    <td className="py-2.5 pr-3 text-[var(--ink-secondary)]">{po.items.join(", ")}</td>
                    <td className="py-2.5 text-right font-semibold text-[var(--ink-primary)] tabular-nums">
                      {formatInr(po.expected_amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </details>
    </div>
  );
}
