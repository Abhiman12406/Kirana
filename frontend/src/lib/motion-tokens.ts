/**
 * Motion Foundations — canonical timing, distance, scale, and spring tokens.
 * All motion values across the app must import from here (no inline magic numbers).
 */

export const motionTokens = {
  duration: {
    instant: 0.08,
    fast: 0.16,
    normal: 0.28,
    slow: 0.48,
    crawl: 1.1,
  },
  easing: {
    smooth: [0.22, 1, 0.36, 1] as const,
    linear: "linear" as const,
  },
  distance: {
    sm: 6,
    md: 12,
    lg: 20,
    xl: 32,
  },
  scale: {
    press: 0.97,
    hover: 1.015,
    pop: 1.03,
  },
} as const;

export const springs = {
  snappy: {
    type: "spring" as const,
    stiffness: 460,
    damping: 32,
    mass: 0.8,
  },
  gentle: {
    type: "spring" as const,
    stiffness: 280,
    damping: 26,
    mass: 0.9,
  },
  release: {
    type: "spring" as const,
    stiffness: 350,
    damping: 28,
  },
} as const;

export const SWIPE_DISMISS_OFFSET_PX = 120;
export const SWIPE_DISMISS_VELOCITY_PX = 500;
