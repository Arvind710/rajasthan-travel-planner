"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface DayNavProps {
  dayNumbers: number[];
  activeDay: number | null;
  onSelect: (day: number) => void;
  className?: string;
}

/** Sticky day-nav — horizontal chip rail on mobile, side rail on desktop (phase-7 §4.4). Purely presentational; scroll-spy state is computed by the parent's `useScrollSpy`. */
export function DayNav({ dayNumbers, activeDay, onSelect, className }: DayNavProps) {
  return (
    <nav
      aria-label="Jump to day"
      className={cn(
        "sticky top-0 z-10 -mx-4 flex gap-2 overflow-x-auto border-b border-border-subtle bg-surface-page/95 px-4 py-3 backdrop-blur",
        "lg:top-20 lg:mx-0 lg:w-28 lg:flex-none lg:flex-col lg:overflow-visible lg:border-b-0 lg:bg-transparent lg:px-0 lg:py-0 lg:backdrop-blur-none",
        className,
      )}
    >
      {dayNumbers.map((day) => (
        <button
          key={day}
          type="button"
          onClick={() => onSelect(day)}
          aria-current={activeDay === day ? "true" : undefined}
          className={cn(
            "flex h-11 flex-none items-center justify-center rounded-full border px-4 text-small font-medium transition-colors duration-150 focus-visible:outline-none lg:w-full lg:justify-start lg:rounded-[var(--radius-control)]",
            activeDay === day
              ? "border-indigo-700 bg-indigo-700 text-fg-inverse"
              : "border-border-default bg-surface-raised text-fg-primary hover:bg-surface-sunken",
          )}
        >
          Day {day}
        </button>
      ))}
    </nav>
  );
}

/** IntersectionObserver-based scroll-spy over a set of day section elements — drives both DayNav highlighting and RouteMap's day-layer sync (phase-7 §4.4). */
export function useScrollSpyDays(dayNumbers: number[]): {
  activeDay: number | null;
  registerRef: (day: number) => (el: HTMLElement | null) => void;
  scrollToDay: (day: number) => void;
} {
  const [activeDay, setActiveDay] = React.useState<number | null>(dayNumbers[0] ?? null);
  const elementsRef = React.useRef<Map<number, HTMLElement>>(new Map());
  const visibleRatios = React.useRef<Map<number, number>>(new Map());

  React.useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const day = Number(entry.target.getAttribute("data-day"));
          visibleRatios.current.set(day, entry.isIntersecting ? entry.intersectionRatio : 0);
        }
        let best: { day: number; ratio: number } | null = null;
        for (const [day, ratio] of visibleRatios.current) {
          if (ratio > 0 && (!best || ratio > best.ratio)) best = { day, ratio };
        }
        if (best) setActiveDay(best.day);
      },
      { threshold: [0, 0.25, 0.5, 0.75, 1], rootMargin: "-96px 0px -60% 0px" },
    );

    for (const el of elementsRef.current.values()) observer.observe(el);
    return () => observer.disconnect();
  }, [dayNumbers.length]);

  const registerRef = React.useCallback(
    (day: number) => (el: HTMLElement | null) => {
      if (el) {
        el.setAttribute("data-day", String(day));
        elementsRef.current.set(day, el);
      } else {
        elementsRef.current.delete(day);
      }
    },
    [],
  );

  const scrollToDay = React.useCallback((day: number) => {
    const reducedMotion = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    elementsRef.current.get(day)?.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
    setActiveDay(day);
  }, []);

  return { activeDay, registerRef, scrollToDay };
}
