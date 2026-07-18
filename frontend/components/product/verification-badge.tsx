"use client";

import * as React from "react";
import { BadgeCheck, AlertTriangle, HelpCircle, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import type { Verification, VerificationStatus } from "@/lib/types/plan";

const STATUS_META: Record<VerificationStatus, { label: string; icon: React.ComponentType<{ className?: string }>; variant: "verified" | "flag" | "neutral" | "dead" }> = {
  verified: { label: "Verified", icon: BadgeCheck, variant: "verified" },
  stale: { label: "Stale", icon: AlertTriangle, variant: "flag" },
  unverified: { label: "Unverified", icon: HelpCircle, variant: "neutral" },
  dead: { label: "Dead link", icon: XCircle, variant: "dead" },
};

function formatCheckedAt(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return `price as of ${d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`;
}

export interface VerificationBadgeProps {
  verification?: Verification | null;
  className?: string;
}

export function VerificationBadge({ verification, className }: VerificationBadgeProps) {
  const status = verification?.status ?? "unverified";
  const meta = STATUS_META[status];
  const Icon = meta.icon;
  const checkedAtLabel = formatCheckedAt(verification?.checked_at);

  const badge = (
    <Badge variant={meta.variant} className={className}>
      <Icon className="h-3 w-3" aria-hidden="true" />
      {meta.label}
    </Badge>
  );

  if (!checkedAtLabel) return badge;

  return (
    <TooltipProvider>
      <Tooltip delayDuration={200}>
        <TooltipTrigger asChild>
          <button type="button" className="inline-flex h-11 items-center focus-visible:outline-none">
            {badge}
          </button>
        </TooltipTrigger>
        <TooltipContent>{checkedAtLabel}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
