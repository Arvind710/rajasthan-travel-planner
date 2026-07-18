"use client";

import * as React from "react";
import { Compass, Hotel, UtensilsCrossed, Wallet, ShieldCheck, Route, Sparkle, Loader2, Check } from "lucide-react";
import { cn } from "@/lib/utils";

export type AgentStatus = "idle" | "working" | "done";

const AGENT_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  routing: Route,
  itinerary: Compass,
  stays: Hotel,
  food: UtensilsCrossed,
  budget: Wallet,
  verify: ShieldCheck,
  critic: Sparkle,
};

export interface AgentChipProps {
  agent: string;
  label: string;
  status: AgentStatus;
  city?: string | null;
  className?: string;
}

/** Agent icon + label + status, with a working shimmer per the SSE agent_status stream. */
export function AgentChip({ agent, label, status, city, className }: AgentChipProps) {
  const Icon = AGENT_ICONS[agent] ?? Sparkle;

  return (
    <div
      className={cn(
        "relative inline-flex items-center gap-2 overflow-hidden rounded-full border px-3 py-1.5 text-small transition-colors duration-300",
        status === "done" && "border-status-verified/40 bg-status-verified/10 text-status-verified",
        status === "working" && "border-indigo-600 bg-surface-indigo-soft text-indigo-700",
        status === "idle" && "border-border-default bg-surface-sunken text-fg-tertiary",
        className,
      )}
      aria-live="polite"
    >
      {status === "working" && (
        <span
          aria-hidden="true"
          className="absolute inset-0 -translate-x-full animate-[shimmer_1.6s_ease-in-out_infinite] bg-gradient-to-r from-transparent via-white/40 to-transparent motion-reduce:hidden"
        />
      )}
      {status === "working" ? (
        <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
      ) : status === "done" ? (
        <Check className="h-3.5 w-3.5" aria-hidden="true" />
      ) : (
        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      <span className="relative font-medium">
        {label}
        {city ? ` · ${city}` : ""}
      </span>
      <span className="sr-only">{status === "working" ? "still working" : status === "done" ? "done" : "idle"}</span>
    </div>
  );
}
