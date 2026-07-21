"use client";

import * as React from "react";
import { XCircle } from "lucide-react";
import type { ReasoningLayer } from "@/lib/types/plan";
import { cn } from "@/lib/utils";

export interface WhyThisPlanProps {
  reasoning: ReasoningLayer;
  className?: string;
}

/**
 * The reasoning layer (problem-statement §8.2, phase-7 §4.4) — the
 * product's trust engine. Rejected options render struck-through, then
 * explained, never just silently omitted.
 */
const REJECTED_PREVIEW_COUNT = 3;

export function WhyThisPlan({ reasoning, className }: WhyThisPlanProps) {
  const [rejectedExpanded, setRejectedExpanded] = React.useState(false);
  const blocks: Array<{ title: string; text: string | null | undefined }> = [
    { title: "Why these cities, in this order", text: reasoning.city_sequence_rationale },
    { title: "Why these dates & timings", text: reasoning.date_timing_rationale },
    { title: "Budget & pace trade-offs", text: reasoning.budget_pace_tradeoffs },
  ];

  return (
    <section aria-labelledby="why-this-plan-heading" className={cn("flex flex-col gap-6", className)}>
      <div>
        <p className="text-caption font-semibold uppercase tracking-widest text-indigo-700">The reasoning layer</p>
        <h2 id="why-this-plan-heading" className="mt-1 text-h1 text-fg-primary">
          Why this plan
        </h2>
        {reasoning.rationale && <p className="mt-2 max-w-2xl text-body text-fg-secondary">{reasoning.rationale}</p>}
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        {blocks
          .filter((b) => b.text)
          .map((b) => (
            <div key={b.title} className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
              <p className="text-caption font-semibold text-fg-tertiary">{b.title}</p>
              <p className="mt-1 text-small text-fg-primary">{b.text}</p>
            </div>
          ))}
      </div>

      {reasoning.rejected_options && reasoning.rejected_options.length > 0 && (
        <div>
          <p className="text-caption font-semibold uppercase tracking-wide text-fg-tertiary">
            What we considered and dropped
            <span className="ml-1.5 font-normal text-fg-tertiary/70">({reasoning.rejected_options.length})</span>
          </p>
          <ul className="mt-2 flex flex-col gap-2">
            {(rejectedExpanded ? reasoning.rejected_options : reasoning.rejected_options.slice(0, REJECTED_PREVIEW_COUNT)).map((opt) => (
              <li
                key={opt.option_name}
                className="flex items-start gap-2 rounded-[var(--radius-control)] border border-border-subtle bg-surface-sunken px-3 py-2 text-small"
              >
                <XCircle className="mt-0.5 h-3.5 w-3.5 flex-none text-fg-tertiary" aria-hidden="true" />
                <span>
                  <span className="text-fg-tertiary line-through">{opt.option_name}</span>
                  <span className="text-fg-secondary">: {opt.reason}</span>
                </span>
              </li>
            ))}
          </ul>
          {reasoning.rejected_options.length > REJECTED_PREVIEW_COUNT && (
            <button
              type="button"
              onClick={() => setRejectedExpanded((v) => !v)}
              aria-expanded={rejectedExpanded}
              className="mt-2 inline-flex h-9 items-center text-caption font-semibold text-fg-link underline underline-offset-2 hover:no-underline"
            >
              {rejectedExpanded
                ? "Show fewer"
                : `Show ${reasoning.rejected_options.length - REJECTED_PREVIEW_COUNT} more`}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
