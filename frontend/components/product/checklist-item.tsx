"use client";

import * as React from "react";
import { AlertOctagon, Clock, CalendarClock, Circle, Check } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { cn } from "@/lib/utils";
import type { BookingChecklistItem } from "@/lib/types/plan";

type Urgency = "overdue" | "urgent" | "soon" | "later" | "unknown";

function urgencyOf(deadline: string | null | undefined): Urgency {
  if (!deadline) return "unknown";
  const d = new Date(deadline);
  if (Number.isNaN(d.getTime())) return "unknown";
  const days = (d.getTime() - Date.now()) / 86_400_000;
  if (days < 0) return "overdue";
  if (days <= 3) return "urgent";
  if (days <= 14) return "soon";
  return "later";
}

const URGENCY_STYLES: Record<Urgency, { icon: React.ComponentType<{ className?: string }>; className: string }> = {
  overdue: { icon: AlertOctagon, className: "text-fg-danger" },
  urgent: { icon: AlertOctagon, className: "text-status-flag" },
  soon: { icon: Clock, className: "text-marigold-text" },
  later: { icon: CalendarClock, className: "text-fg-tertiary" },
  unknown: { icon: Circle, className: "text-fg-tertiary" },
};

export interface ChecklistItemProps {
  item: BookingChecklistItem;
  checked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  className?: string;
}

export function ChecklistItem({ item, checked = false, onCheckedChange, className }: ChecklistItemProps) {
  const urgency = urgencyOf(item.deadline);
  const { icon: Icon, className: urgencyClass } = URGENCY_STYLES[urgency];
  const id = React.useId();

  return (
    <li
      className={cn(
        "flex items-center gap-1 rounded-[var(--radius-control)] border border-border-subtle bg-surface-raised py-1 pl-1 pr-3",
        checked && "opacity-60",
        className,
      )}
    >
      <Checkbox id={id} checked={checked} onCheckedChange={(v) => onCheckedChange?.(v === true)} />
      <label htmlFor={id} className="flex-1 cursor-pointer">
        <p className={cn("text-small font-medium text-fg-primary", checked && "line-through")}>{item.task}</p>
        {item.deadline && (
          <p className={cn("mt-0.5 inline-flex items-center gap-1 text-caption", urgencyClass)}>
            <Icon className="h-3 w-3" aria-hidden="true" />
            {item.deadline}
          </p>
        )}
      </label>
      {checked && <Check className="h-4 w-4 flex-none text-status-verified" aria-hidden="true" />}
    </li>
  );
}
