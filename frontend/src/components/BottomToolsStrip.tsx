"use client";

import { useState } from "react";
import { ChevronDown, Lock, MessageSquare, ReceiptText } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { motionTokens, springs } from "@/lib/motion-tokens";
import { useSafeMotion } from "@/hooks/use-reduced-motion";
import type {
  AgentTopologyResponse,
  PurchaseOrder,
  Supplier,
} from "@/lib/api";
import { formatInr, LANGUAGE_META } from "@/lib/format";
import { AssistantChatCard } from "@/components/AssistantChatCard";

interface BottomToolsStripProps {
  topology: AgentTopologyResponse | null;
  suppliers: Supplier[];
  purchaseOrders: PurchaseOrder[];
}

type ToolTab = "assistant" | "vault";

export function BottomToolsStrip({
  topology,
  suppliers,
  purchaseOrders,
}: BottomToolsStripProps) {
  const [activeTab, setActiveTab] = useState<ToolTab>("assistant");
  const [isOpen, setIsOpen] = useState(false);
  const safeReveal = useSafeMotion(motionTokens.distance.md);
  const safePanel = useSafeMotion(motionTokens.distance.sm);

  const handleTabClick = (tab: ToolTab) => {
    if (isOpen && activeTab === tab) {
      setIsOpen(false);
      return;
    }
    setActiveTab(tab);
    setIsOpen(true);
  };

  return (
    <motion.section
      aria-label="Assistant and master vault tools"
      initial={safeReveal.initial}
      whileInView={safeReveal.animate}
      viewport={{ once: true, margin: "-40px" }}
      transition={{
        duration: motionTokens.duration.normal,
        ease: motionTokens.easing.smooth,
      }}
      className="liquid-glass overflow-hidden rounded-2xl"
    >
      {/* Unified Tool Bar Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
        <div
          role="tablist"
          aria-label="Workspace utilities"
          className="flex flex-wrap items-center gap-2"
        >
          <button
            type="button"
            role="tab"
            id="tab-assistant"
            aria-selected={isOpen && activeTab === "assistant"}
            aria-controls="panel-assistant"
            onClick={() => handleTabClick("assistant")}
            className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-[13px] font-semibold transition-colors duration-150 ${
              isOpen && activeTab === "assistant"
                ? "bg-[var(--bg-ink)] text-white shadow-sm"
                : "border border-[var(--border-hairline)] bg-white/70 text-[var(--ink-primary)] hover:bg-white"
            }`}
          >
            <MessageSquare
              className={`h-4 w-4 ${
                isOpen && activeTab === "assistant"
                  ? "text-teal-300"
                  : "text-[var(--accent-primary)]"
              }`}
              aria-hidden="true"
            />
            <span>Ask assistant (EN, हिंदी, मराठी)</span>
          </button>

          <button
            type="button"
            role="tab"
            id="tab-vault"
            aria-selected={isOpen && activeTab === "vault"}
            aria-controls="panel-vault"
            onClick={() => handleTabClick("vault")}
            className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-[13px] font-semibold transition-colors duration-150 ${
              isOpen && activeTab === "vault"
                ? "bg-[var(--bg-ink)] text-white shadow-sm"
                : "border border-[var(--border-hairline)] bg-white/70 text-[var(--ink-primary)] hover:bg-white"
            }`}
          >
            <Lock
              className={`h-4 w-4 ${
                isOpen && activeTab === "vault"
                  ? "text-emerald-300"
                  : "text-emerald-700"
              }`}
              aria-hidden="true"
            />
            <span>
              Verified suppliers ({suppliers.length}) &amp; POs (
              {purchaseOrders.length})
            </span>
          </button>
        </div>

        <button
          type="button"
          onClick={() => setIsOpen((v) => !v)}
          aria-expanded={isOpen}
          aria-label={isOpen ? "Collapse tools panel" : "Expand tools panel"}
          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] font-medium text-[var(--ink-secondary)] transition-colors hover:bg-white/60 hover:text-[var(--ink-primary)]"
        >
          <span>{isOpen ? "Hide" : "Open"}</span>
          <ChevronDown
            className={`h-4 w-4 transition-transform duration-200 ${
              isOpen ? "rotate-180" : ""
            }`}
            aria-hidden="true"
          />
        </button>
      </div>

      {/* Expandable Panel Content */}
      <AnimatePresence initial={false}>
        {isOpen && (
          <motion.div
            key={activeTab}
            initial={safePanel.initial}
            animate={safePanel.animate}
            exit={safePanel.exit}
            transition={springs.gentle}
            className="border-t border-[var(--border-hairline)]"
          >
            {activeTab === "assistant" ? (
              <div
                role="tabpanel"
                id="panel-assistant"
                aria-labelledby="tab-assistant"
              >
                <AssistantChatCard topology={topology} />
              </div>
            ) : (
              <div
                role="tabpanel"
                id="panel-vault"
                aria-labelledby="tab-vault"
                className="grid gap-6 p-5 text-[13px] lg:grid-cols-2"
              >
                {/* Verified Suppliers List */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="flex items-center gap-1.5 text-[15px] font-semibold text-[var(--ink-primary)]">
                      <Lock
                        className="h-4 w-4 text-emerald-700"
                        aria-hidden="true"
                      />
                      Verified supplier master (read-only)
                    </h3>
                    <span className="rounded-full bg-emerald-100/80 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                      Protected
                    </span>
                  </div>

                  <ul className="divide-y divide-[var(--border-hairline)] overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-white/60">
                    {suppliers.map((s) => (
                      <li
                        key={s.supplier_id}
                        className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-[var(--ink-primary)]">
                              {s.name}
                            </span>
                            <span className="rounded bg-slate-900/5 px-1.5 py-0.5 text-[11px] font-medium text-[var(--ink-secondary)] tabular-nums">
                              {s.supplier_id}
                            </span>
                          </div>
                          <p className="mt-0.5 font-mono text-[12px] text-[var(--ink-secondary)] tabular-nums">
                            {s.bank_account} · {s.upi_id}
                          </p>
                        </div>
                        <span className="rounded-full border border-[var(--border-hairline)] bg-white px-2.5 py-0.5 text-[12px] font-medium text-[var(--ink-primary)]">
                          {LANGUAGE_META[s.language].nativeLabel}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>

                {/* Purchase Orders List */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="flex items-center gap-1.5 text-[15px] font-semibold text-[var(--ink-primary)]">
                      <ReceiptText
                        className="h-4 w-4 text-[var(--accent-primary)]"
                        aria-hidden="true"
                      />
                      Purchase orders
                    </h3>
                    <span className="text-[12px] font-medium text-[var(--ink-secondary)] tabular-nums">
                      {purchaseOrders.length} active POs
                    </span>
                  </div>

                  <ul className="divide-y divide-[var(--border-hairline)] overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-white/60">
                    {purchaseOrders.map((po) => (
                      <li
                        key={po.po_id}
                        className="flex items-start justify-between gap-3 px-4 py-3"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-[var(--ink-primary)] tabular-nums">
                              {po.po_id}
                            </span>
                            <span className="text-[12px] text-[var(--ink-secondary)] tabular-nums">
                              {po.supplier_id}
                            </span>
                          </div>
                          <p className="mt-0.5 text-[12px] text-[var(--ink-secondary)]">
                            {po.items.join(", ")}
                          </p>
                        </div>
                        <span className="shrink-0 font-bold text-[var(--ink-primary)] tabular-nums">
                          {formatInr(po.expected_amount)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </motion.section>
  );
}
