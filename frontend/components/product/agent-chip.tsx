"use client";

import * as React from "react";
import {
  Compass,
  Hotel,
  UtensilsCrossed,
  Wallet,
  ShieldCheck,
  Route,
  Sparkle,
  Loader2,
  Check,
  MessageCircleQuestion,
  Lock,
  Newspaper,
  Car,
  Palmtree,
  BookOpenCheck,
} from "lucide-react";
import { cn } from "@/lib/utils";

export type AgentStatus = "idle" | "working" | "done";

// Every `agent` name the backend's AgentStatusEvent actually publishes
// (backend/app/orchestrator/states.py) — see CLAUDE.md's "don't invent
// contracts" spirit: this roster is a mirror of real event payloads, not a
// wishlist. `Sparkle` is the fallback for anything not listed here, so a
// backend-added agent name still renders sanely (no crash, generic icon).
const AGENT_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  intake: MessageCircleQuestion,
  clarify: MessageCircleQuestion,
  profile_freeze: Lock,
  route_search: Route,
  routing: Route,
  local_intel: Newspaper,
  itinerary: Compass,
  stays: Hotel,
  transport: Car,
  food: UtensilsCrossed,
  experiences: Palmtree,
  budget: Wallet,
  budget_reconcile: Wallet,
  critic: Sparkle,
  verify: ShieldCheck,
  compose: BookOpenCheck,
  composer: BookOpenCheck,
};

/** Human-readable roster labels for the generation-theatre rail (phase-7 §4.3). */
export const AGENT_LABELS: Record<string, string> = {
  intake: "Reading your request",
  clarify: "Clarifying",
  profile_freeze: "Locking profile",
  route_search: "Routing",
  routing: "Routing",
  local_intel: "Local intel",
  itinerary: "Itinerary",
  stays: "Stays",
  transport: "Transport",
  food: "Food & dining",
  experiences: "Experiences",
  budget: "Budget",
  budget_reconcile: "Budget",
  critic: "Taste critic",
  verify: "Verification",
  compose: "Composing",
  composer: "Composing",
};

/** The roster order shown in the generation theatre's agent rail (phase-7 §4.3) — mirrors SECTION_BUILD_DOMAINS plus the surrounding pipeline stages. */
export const AGENT_ROSTER_ORDER = [
  "route_search",
  "local_intel",
  "itinerary",
  "stays",
  "transport",
  "food",
  "experiences",
  "budget_reconcile",
  "critic",
  "verify",
] as const;

export function agentLabel(agent: string): string {
  return AGENT_LABELS[agent] ?? agent.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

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
