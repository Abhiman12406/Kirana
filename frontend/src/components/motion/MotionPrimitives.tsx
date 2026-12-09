"use client";

import { useEffect, useRef } from "react";
import { animate } from "motion";
import { motion, useAnimation, useReducedMotion } from "motion/react";
import { motionTokens } from "@/lib/motion-tokens";
import { formatInr } from "@/lib/format";

/**
 * Live status dot that pauses infinite animation when the browser tab is hidden (Rule 2 & 7).
 */
export function PulseStatusDot({ active = true }: { active?: boolean }) {
  const controls = useAnimation();
  const prefersReduced = useReducedMotion();

  useEffect(() => {
    if (!active || prefersReduced) {
      controls.stop();
      return;
    }

    const pulse = () =>
      controls.start({
        scale: [1, motionTokens.scale.pop * 1.25, 1],
        opacity: [1, 0.55, 1],
        transition: {
          repeat: Infinity,
          duration: motionTokens.duration.crawl * 1.4,
          ease: motionTokens.easing.smooth,
        },
      });

    const handleVisibility = () => {
      if (document.visibilityState === "hidden") controls.stop();
      else void pulse();
    };

    void pulse();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      controls.stop();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [active, controls, prefersReduced]);

  return (
    <motion.span
      aria-hidden="true"
      className={`inline-block h-2 w-2 rounded-full ${
        active ? "bg-emerald-400" : "bg-amber-400"
      }`}
      animate={controls}
    />
  );
}

/**
 * Smooth imperative INR currency counter using motion's animate() with cleanup (Rule 6 & 7).
 */
export function AnimatedInrCounter({ value }: { value: number }) {
  const nodeRef = useRef<HTMLSpanElement>(null);
  const prevValueRef = useRef<number>(value);
  const prefersReduced = useReducedMotion();

  useEffect(() => {
    const node = nodeRef.current;
    if (!node) return;

    if (prefersReduced) {
      node.textContent = formatInr(value);
      prevValueRef.current = value;
      return;
    }

    const from = prevValueRef.current;
    const controls = animate(from, value, {
      duration: motionTokens.duration.slow,
      ease: motionTokens.easing.smooth,
      onUpdate: (latest) => {
        if (nodeRef.current) {
          nodeRef.current.textContent = formatInr(Math.round(latest));
        }
      },
      onComplete: () => {
        if (nodeRef.current) {
          nodeRef.current.textContent = formatInr(value);
        }
        prevValueRef.current = value;
      },
    });

    return () => controls.stop();
  }, [value, prefersReduced]);

  return <span ref={nodeRef}>{formatInr(value)}</span>;
}

/**
 * SVG circular stroke progress ring using motionTokens (Rule 6).
 */
export function ProgressRing({
  progress,
  size = 38,
  strokeWidth = 4,
}: {
  progress: number;
  size?: number;
  strokeWidth?: number;
}) {
  const prefersReduced = useReducedMotion();
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, progress));
  const offset = circumference - (clamped / 100) * circumference;

  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      aria-hidden="true"
      className="shrink-0"
    >
      <circle
        cx={size / 2}
        cy={size / 2}
        r={radius}
        fill="none"
        stroke="rgba(148, 163, 184, 0.25)"
        strokeWidth={strokeWidth}
      />
      <motion.circle
        cx={size / 2}
        cy={size / 2}
        r={radius}
        fill="none"
        stroke="var(--accent-primary)"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeDasharray={circumference}
        initial={false}
        animate={{ strokeDashoffset: offset }}
        transition={
          prefersReduced
            ? { duration: 0 }
            : { duration: motionTokens.duration.slow, ease: motionTokens.easing.smooth }
        }
        style={{ rotate: -90, transformOrigin: "center" }}
      />
    </svg>
  );
}

/**
 * Shimmer skeleton that pauses on hidden tab visibility (Rule 2, 6, 7).
 */
export function ShimmerSkeleton({ className = "" }: { className?: string }) {
  const controls = useAnimation();
  const prefersReduced = useReducedMotion();

  useEffect(() => {
    if (prefersReduced) {
      controls.stop();
      return;
    }

    const play = () =>
      controls.start({
        x: ["-100%", "100%"],
        transition: {
          repeat: Infinity,
          duration: motionTokens.duration.crawl,
          ease: motionTokens.easing.linear,
        },
      });

    const handleVisibility = () => {
      if (document.visibilityState === "hidden") controls.stop();
      else void play();
    };

    void play();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      controls.stop();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [controls, prefersReduced]);

  return (
    <div className={`relative overflow-hidden rounded-lg bg-slate-200/70 ${className}`}>
      <motion.div
        className="absolute inset-0 bg-gradient-to-r from-transparent via-white/70 to-transparent"
        initial={{ x: "-100%" }}
        animate={controls}
      />
    </div>
  );
}
