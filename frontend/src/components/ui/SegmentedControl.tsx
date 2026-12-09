"use client";

import { useCallback, useRef } from "react";
import { motion } from "motion/react";
import { motionTokens, springs } from "@/lib/motion-tokens";

export interface SegmentedOption<T extends string> {
  id: T;
  label: string;
  count?: number;
}

interface SegmentedControlProps<T extends string> {
  options: readonly SegmentedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
  layoutId: string;
  size?: "sm" | "md";
  tone?: "dark" | "accent";
}

/**
 * Accessible segmented control with arrow-key navigation and animated active pill.
 */
export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  layoutId,
  size = "md",
  tone = "dark",
}: SegmentedControlProps<T>) {
  const buttonRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent, index: number) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      const delta = e.key === "ArrowRight" ? 1 : -1;
      const nextIndex = (index + delta + options.length) % options.length;
      const nextOption = options[nextIndex];
      if (nextOption) {
        onChange(nextOption.id);
        buttonRefs.current[nextIndex]?.focus();
      }
    },
    [onChange, options]
  );

  const pillColor =
    tone === "accent" ? "bg-[var(--accent-primary)]" : "bg-[var(--bg-ink)]";
  const paddingClass =
    size === "sm" ? "px-2.5 py-1 text-[12px]" : "px-3 py-1.5 text-[13px]";

  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className="liquid-glass-container inline-flex flex-wrap items-center gap-0.5 rounded-xl p-0.5"
    >
      {options.map((option, index) => {
        const active = value === option.id;
        return (
          <motion.button
            key={option.id}
            ref={(el) => {
              buttonRefs.current[index] = el;
            }}
            type="button"
            role="radio"
            aria-checked={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(option.id)}
            onKeyDown={(e) => handleKeyDown(e, index)}
            whileTap={{ scale: motionTokens.scale.press }}
            transition={springs.snappy}
            className={`relative inline-flex items-center gap-1.5 rounded-[10px] font-semibold transition-colors duration-150 ease-out ${paddingClass} ${
              active
                ? "text-white"
                : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
            }`}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                transition={springs.snappy}
                className={`absolute inset-0 rounded-[10px] shadow-sm ${pillColor}`}
              />
            )}
            <span className="relative z-10">{option.label}</span>
            {option.count !== undefined && (
              <span
                className={`relative z-10 rounded-full px-1.5 py-0.2 text-[11px] font-semibold tabular-nums ${
                  active
                    ? "bg-white/20 text-white"
                    : "bg-slate-900/5 text-[var(--ink-secondary)]"
                }`}
              >
                {option.count}
              </span>
            )}
          </motion.button>
        );
      })}
    </div>
  );
}
