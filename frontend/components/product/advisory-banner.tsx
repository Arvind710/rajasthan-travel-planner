"use client";

import * as React from "react";
import { AlertTriangle, Info, WifiOff, RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";

export type AdvisoryTone = "marigold" | "neutral" | "danger";

const TONE_STYLES: Record<AdvisoryTone, string> = {
  marigold: "border-marigold-600/40 bg-surface-marigold/15 text-fg-primary",
  neutral: "border-border-default bg-surface-sunken text-fg-primary",
  danger: "border-danger/40 bg-danger/10 text-fg-primary",
};

export interface AdvisoryBannerProps {
  tone?: AdvisoryTone;
  icon?: "warning" | "info" | "offline" | "reconnect";
  title?: string;
  children: React.ReactNode;
  className?: string;
}

const ICONS = { warning: AlertTriangle, info: Info, offline: WifiOff, reconnect: RefreshCw };

/**
 * A distinct advisory banner — used for seasonal hard warnings (marigold,
 * phase-7 §4.2), friendly degradation notices during generation (§4.3), and
 * the offline/reconnect banners (§4.3, EC-H-12). Never a modal — nothing in
 * this product blocks the flow (phase-7 §7 guardrail).
 */
export function AdvisoryBanner({ tone = "marigold", icon = "warning", title, children, className }: AdvisoryBannerProps) {
  const Icon = ICONS[icon];
  return (
    <div role="status" className={cn("flex items-start gap-3 rounded-[var(--radius-card)] border p-4", TONE_STYLES[tone], className)}>
      <Icon className="mt-0.5 h-4 w-4 flex-none" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        {title && <p className="text-small font-semibold">{title}</p>}
        <p className="text-small text-fg-secondary">{children}</p>
      </div>
    </div>
  );
}
