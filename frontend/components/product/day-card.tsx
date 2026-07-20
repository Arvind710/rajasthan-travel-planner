"use client";

import * as React from "react";
import { Clock, Accessibility, Link2, ShieldHalf, UtensilsCrossed } from "lucide-react";
import { trackProductEvent } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { Day, Activity, MealPick } from "@/lib/types/plan";
import { WhyExpandable } from "@/components/product/why-expandable";
import { VerificationBadge } from "@/components/product/verification-badge";
import { Badge } from "@/components/ui/badge";

function fatigueLevel(day: Day): number {
  const scores = (day.activities ?? []).map((a) => a.fatigue_score).filter((s): s is number => typeof s === "number");
  if (scores.length === 0) return 0;
  return Math.max(...scores);
}

function ActivityRow({ activity, index }: { activity: Activity; index: number }) {
  return (
    <li className="relative flex gap-4 pb-8 last:pb-0">
      {/* Time-block spine */}
      <div className="relative flex w-16 flex-none flex-col items-end pt-0.5 text-right">
        <span className="text-caption font-medium text-fg-tertiary">{activity.time_block}</span>
        <span
          aria-hidden="true"
          className={cn(
            "absolute right-[-21px] top-1 h-3 w-3 rounded-full border-2 border-surface-raised",
            activity.protected ? "bg-marigold-500" : "bg-indigo-700",
          )}
        />
      </div>
      <div className="flex-1 border-l border-border-default pl-6">
        <div
          className={cn(
            "rounded-[var(--radius-control)] border p-4",
            activity.is_free_block
              ? "border-dashed border-border-default bg-surface-sunken/50"
              : "border-border-subtle bg-surface-raised",
          )}
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex items-center gap-2">
              <h4 className="text-h3 text-fg-primary">{activity.name}</h4>
              {activity.protected && (
                <Badge variant="marigold" title="Protected — won't be rescheduled by revisions">
                  <ShieldHalf className="h-3 w-3" aria-hidden="true" />
                  Protected
                </Badge>
              )}
            </div>
            <VerificationBadge verification={activity.verification} />
          </div>

          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-small text-fg-secondary">
            {activity.duration && (
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                {activity.duration}
              </span>
            )}
            {activity.ticket_price && <span>{activity.ticket_price}</span>}
            {activity.accessibility_notes && (
              <span className="inline-flex items-center gap-1" title={activity.accessibility_notes}>
                <Accessibility className="h-3.5 w-3.5" aria-hidden="true" />
                {activity.accessibility_notes}
              </span>
            )}
            {activity.links && activity.links.length > 0 && (
              <a
                href={activity.links[0].url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() =>
                  trackProductEvent("link_clicked", null, {
                    link_type: "activity",
                    label: activity.links?.[0]?.label,
                  })
                }
                className="inline-flex items-center gap-1 text-fg-link underline underline-offset-2 hover:no-underline"
              >
                <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                {activity.links[0].label}
              </a>
            )}
          </div>

          <WhyExpandable meta={activity} id={`activity-${index}-${activity.name}`} className="mt-2" />
        </div>
      </div>
    </li>
  );
}

function MealRow({ meal }: { meal: MealPick }) {
  return (
    <li className="relative flex gap-4 pb-8 last:pb-0">
      <div className="relative flex w-16 flex-none flex-col items-end pt-0.5 text-right">
        <span className="text-caption font-medium text-fg-tertiary capitalize">{meal.meal_slot}</span>
        <span aria-hidden="true" className="absolute right-[-21px] top-1 h-3 w-3 rounded-full border-2 border-surface-raised bg-maroon-700" />
      </div>
      <div className="flex-1 border-l border-border-default pl-6">
        <div className="rounded-[var(--radius-control)] border border-border-subtle bg-surface-raised p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h4 className="inline-flex items-center gap-2 text-h3 text-fg-primary">
              <UtensilsCrossed className="h-4 w-4 text-maroon-700" aria-hidden="true" />
              {meal.restaurant_name}
            </h4>
            <VerificationBadge verification={meal.verification} />
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-small text-fg-secondary">
            {meal.cuisine && <span>{meal.cuisine}</span>}
            {meal.price_band && <span>{meal.price_band}</span>}
            {meal.is_legendary_institution && <Badge variant="marigold">Legendary institution</Badge>}
            {meal.dietary_confirmed && <Badge variant="verified">Dietary confirmed</Badge>}
          </div>
          <WhyExpandable meta={meal} id={`meal-${meal.meal_slot}-${meal.restaurant_name}`} className="mt-2" />
        </div>
      </div>
    </li>
  );
}

export interface DayCardProps {
  day: Day;
  className?: string;
}

/** Day theme header, time-block spine, activity + meal rows, and a fatigue meter. */
export function DayCard({ day, className }: DayCardProps) {
  const fatigue = fatigueLevel(day);
  const fatiguePct = Math.min(100, Math.max(0, fatigue * 10));

  return (
    <section className={cn("rounded-[var(--radius-hero)] border border-border-subtle bg-surface-raised p-6", className)} aria-labelledby={`day-${day.day_number}-heading`}>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4 border-b border-border-subtle pb-4">
        <div>
          <p className="text-caption font-semibold uppercase tracking-wide text-indigo-700">Day {day.day_number}</p>
          <h3 id={`day-${day.day_number}-heading`} className="text-h1 text-fg-primary">
            {day.theme ?? "Free day"}
          </h3>
          {day.city_id && <p className="text-small text-fg-secondary">{day.city_id}</p>}
        </div>
        <div className="flex flex-col items-end gap-1" title={`Fatigue: ${fatigue}/10`}>
          <span className="text-caption text-fg-tertiary">Fatigue</span>
          <div className="h-1.5 w-24 overflow-hidden rounded-full bg-surface-accent" role="meter" aria-valuenow={fatigue} aria-valuemin={0} aria-valuemax={10} aria-label="Day fatigue level">
            <div
              className={cn("h-full rounded-full", fatigue >= 7 ? "bg-maroon-700" : fatigue >= 4 ? "bg-marigold-500" : "bg-status-verified")}
              style={{ width: `${fatiguePct}%` }}
            />
          </div>
        </div>
      </header>

      <WhyExpandable meta={day} id={`day-${day.day_number}-rationale`} className="mb-4" />

      <ol className="flex flex-col">
        {(day.activities ?? []).map((activity, i) => (
          <ActivityRow key={`${activity.name}-${i}`} activity={activity} index={i} />
        ))}
        {(day.meals ?? []).map((meal) => (
          <MealRow key={meal.meal_slot} meal={meal} />
        ))}
      </ol>
    </section>
  );
}
