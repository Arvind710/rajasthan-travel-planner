"use client";

import * as React from "react";
import type { BudgetLedger } from "@/lib/types/plan";
import { WhyExpandable } from "@/components/product/why-expandable";
import { cn } from "@/lib/utils";

export interface LedgerTableProps {
  ledger: BudgetLedger;
  currency?: string;
  className?: string;
}

function formatAmount(amount: number, currency: string) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 0 }).format(amount);
}

export function LedgerTable({ ledger, currency = "INR", className }: LedgerTableProps) {
  const categories = ledger.categories ?? [];

  return (
    <div className={cn("overflow-x-auto rounded-[var(--radius-card)] border border-border-subtle", className)}>
      <table className="w-full min-w-[420px] border-collapse text-small">
        <caption className="sr-only">Trip budget ledger by category</caption>
        <thead>
          <tr className="bg-surface-sunken text-left text-caption uppercase tracking-wide text-fg-tertiary">
            <th scope="col" className="px-4 py-3 font-medium">
              Category
            </th>
            <th scope="col" className="px-4 py-3 text-right font-medium">
              Amount
            </th>
            <th scope="col" className="px-4 py-3 font-medium">
              Notes
            </th>
          </tr>
        </thead>
        <tbody>
          {categories.map((cat) => (
            <tr key={cat.category} className="border-t border-border-subtle">
              <td className="px-4 py-3 font-medium text-fg-primary">{cat.category}</td>
              <td className="px-4 py-3 text-right tabular-nums text-fg-primary">{formatAmount(cat.amount, currency)}</td>
              <td className="px-4 py-3 text-fg-secondary">{cat.notes ?? "—"}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t-2 border-border-default bg-surface-sunken font-semibold text-fg-primary">
            <td className="px-4 py-3">Total estimated</td>
            <td className="px-4 py-3 text-right tabular-nums">{formatAmount(ledger.total_estimated, currency)}</td>
            <td className="px-4 py-3" />
          </tr>
        </tfoot>
      </table>
      <div className="flex flex-col gap-2 border-t border-border-subtle p-4">
        {ledger.cash_vs_card_guidance && <p className="text-small text-fg-secondary">{ledger.cash_vs_card_guidance}</p>}
        {ledger.levers_to_cut_or_upgrade && ledger.levers_to_cut_or_upgrade.length > 0 && (
          <ul className="list-inside list-disc text-small text-fg-secondary">
            {ledger.levers_to_cut_or_upgrade.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        )}
        <WhyExpandable meta={ledger} id="ledger-rationale" />
      </div>
    </div>
  );
}
