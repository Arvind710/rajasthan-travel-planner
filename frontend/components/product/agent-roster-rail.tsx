"use client";

import * as React from "react";
import { AgentChip, AGENT_ROSTER_ORDER, agentLabel } from "@/components/product/agent-chip";
import { usePlanStore } from "@/lib/plan-store";
import { cn } from "@/lib/utils";

export interface AgentRosterRailProps {
  className?: string;
}

/** The generation theatre's agent roster — a bottom sheet on mobile, a sticky side rail on desktop (phase-7 §4.3). */
export function AgentRosterRail({ className }: AgentRosterRailProps) {
  const agentStatuses = usePlanStore((s) => s.agentStatuses);

  return (
    <aside
      aria-label="Agent activity"
      className={cn(
        "sticky bottom-0 z-10 -mx-4 flex gap-2 overflow-x-auto border-t border-border-subtle bg-surface-page/95 px-4 py-3 backdrop-blur",
        "lg:top-20 lg:mx-0 lg:w-64 lg:flex-none lg:flex-col lg:overflow-visible lg:border-t-0 lg:bg-transparent lg:px-0 lg:py-0 lg:backdrop-blur-none",
        className,
      )}
    >
      {AGENT_ROSTER_ORDER.map((agent) => {
        const state = agentStatuses[agent];
        return (
          <AgentChip
            key={agent}
            agent={agent}
            label={agentLabel(agent)}
            status={state?.status ?? "idle"}
            city={state?.city}
            className="flex-none lg:w-full lg:justify-start"
          />
        );
      })}
    </aside>
  );
}
