"use client";

import * as React from "react";
import { Sparkles } from "lucide-react";
import type { TripAtAGlance, BudgetLedger } from "@/lib/types/plan";
import { WhyExpandable } from "@/components/product/why-expandable";
import { cn } from "@/lib/utils";

function parseRupeeAmount(text: string | null | undefined): number | null {
  if (!text) return null;
  const match = text.replace(/,/g, "").match(/(\d+(?:\.\d+)?)/);
  return match ? Number(match[1]) : null;
}

export interface PlanHeroProps {
  atAGlance: TripAtAGlance;
  ledger?: BudgetLedger;
  className?: string;
}

/** Trip at a Glance (phase-7 §4.4 hero, problem-statement §8.1): theme one-liner, route summary, nights-per-city strip, budget-vs-estimate dial, best-single-decision highlight. */
export function PlanHero({ atAGlance, ledger, className }: PlanHeroProps) {
  const citySequence = atAGlance.city_sequence ?? [];
  const nightsPerCity = atAGlance.nights_per_city ?? [];
  const budgetStated = parseRupeeAmount(atAGlance.total_budget_estimate);
  const budgetActual = ledger?.total_estimated;
  const budgetPct = budgetStated && budgetActual ? Math.min(150, Math.round((budgetActual / budgetStated) * 100)) : null;

  return (
    <header className={cn("flex flex-col gap-6 rounded-[var(--radius-hero)] border border-border-subtle bg-surface-raised p-6 sm:p-8", className)}>
      <div>
        <p className="text-caption font-semibold uppercase tracking-widest text-indigo-700">Your trip, in one line</p>
        <h1 className="mt-1 text-display text-fg-primary">{atAGlance.trip_theme ?? "Your Rajasthan trip"}</h1>
      </div>

      {citySequence.length > 0 && (
        <ol className="flex flex-wrap items-center gap-2" aria-label="Route, city by city">
          {citySequence.map((city, i) => (
            <li key={`${city}-${i}`} className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-border-default bg-surface-sunken px-3 py-1.5 text-small font-medium text-fg-primary">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-700 text-caption font-semibold text-fg-inverse">
                  {i + 1}
                </span>
                {city}
                {nightsPerCity[i] !== undefined && <span className="text-fg-tertiary">· {nightsPerCity[i]}n</span>}
              </span>
              {i < citySequence.length - 1 && (
                <span className="text-fg-tertiary" aria-hidden="true">
                  →
                </span>
              )}
            </li>
          ))}
        </ol>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        {atAGlance.best_single_decision && (
          <div className="rounded-[var(--radius-card)] border border-marigold-600/30 bg-surface-marigold/10 p-4">
            <p className="inline-flex items-center gap-1.5 text-caption font-semibold uppercase tracking-wide text-marigold-text">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              Best single decision
            </p>
            <p className="mt-1 text-small text-fg-primary">{atAGlance.best_single_decision}</p>
          </div>
        )}

        {(atAGlance.total_budget_estimate || budgetActual !== undefined) && (
          <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-sunken p-4">
            <p className="text-caption font-semibold uppercase tracking-wide text-fg-tertiary">Budget vs. estimate</p>
            {atAGlance.total_budget_estimate && <p className="mt-1 text-small text-fg-primary">{atAGlance.total_budget_estimate}</p>}
            {budgetPct !== null && (
              <div className="mt-2">
                <div
                  className="h-2 w-full overflow-hidden rounded-full bg-surface-accent"
                  role="meter"
                  aria-valuenow={budgetPct}
                  aria-valuemin={0}
                  aria-valuemax={150}
                  aria-label="Estimated spend as a percentage of stated budget"
                >
                  <div
                    className={cn("h-full rounded-full", budgetPct > 100 ? "bg-status-flag" : "bg-status-verified")}
                    style={{ width: `${Math.min(100, budgetPct)}%` }}
                  />
                </div>
                <p className="mt-1 text-caption text-fg-tertiary">
                  Estimated at {budgetPct}% of stated budget
                  {ledger?.total_estimated !== undefined &&
                    ` (₹${ledger.total_estimated.toLocaleString("en-IN")})`}
                </p>
              </div>
            )}
          </div>
        )}
      </div>

      <WhyExpandable meta={atAGlance} id="at-a-glance-rationale" />
    </header>
  );
}
