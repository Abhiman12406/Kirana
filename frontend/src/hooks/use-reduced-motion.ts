"use client";

import { useReducedMotion } from "motion/react";
import { motionTokens } from "@/lib/motion-tokens";

export function useSafeMotion(distance: number = motionTokens.distance.md) {
  const prefersReduced = useReducedMotion();

  if (prefersReduced) {
    return {
      prefersReduced: true,
      initial: { opacity: 0 },
      animate: { opacity: 1 },
      exit: { opacity: 0 },
    };
  }

  return {
    prefersReduced: false,
    initial: { opacity: 0, y: distance },
    animate: { opacity: 1, y: 0 },
    exit: { opacity: 0, y: distance },
  };
}
