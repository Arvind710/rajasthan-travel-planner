"use client";

import * as React from "react";
import { Luggage, ShieldAlert, CloudRain, PhoneCall } from "lucide-react";
import type { PlanDocument } from "@/lib/types/plan";
import { PlanHero } from "@/components/product/plan-hero";
import { WhyThisPlan } from "@/components/product/why-this-plan";
import { DayNav, useScrollSpyDays } from "@/components/product/day-nav";
import { DayCard } from "@/components/product/day-card";
import { StayCard } from "@/components/product/stay-card";
import { LedgerTable } from "@/components/product/ledger-table";
import { ChecklistItem } from "@/components/product/checklist-item";
import { WhyExpandable } from "@/components/product/why-expandable";
import { VerificationBadge } from "@/components/product/verification-badge";
import { RouteMapLazy } from "@/components/product/route-map-lazy";
import { useDiffHighlight } from "@/lib/use-diff-highlight";
import { cn } from "@/lib/utils";

export interface PlanDocumentViewProps {
  plan: PlanDocument;
  headerActions?: React.ReactNode;
  className?: string;
}

function SectionHeading({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <h2 id={id} className="text-h1 text-fg-primary">
      {children}
    </h2>
  );
}

/**
 * The plan document (phase-7 §4.4, problem-statement §8) — one continuous
 * editorial scroll: hero, the reasoning layer, day-by-day with a
 * scroll-spy'd sticky day-nav synced to the route map, then stays,
 * logistics, budget, practical companion, and contingencies. `plan_delta`
 * revisions flash the affected day/section marigold briefly
 * (`useDiffHighlight`) so the diff is visible, not just applied silently.
 */
export function PlanDocumentView({ plan, headerActions, className }: PlanDocumentViewProps) {
  const days = React.useMemo(() => plan.days ?? [], [plan.days]);
  const dayNumbers = React.useMemo(() => days.map((d) => d.day_number), [days]);
  const { activeDay, registerRef, scrollToDay } = useScrollSpyDays(dayNumbers);
  const { flashingDays, flashingSections } = useDiffHighlight();

  const citySequence = plan.at_a_glance?.city_sequence ?? [];
  const cityToDayNumber = React.useMemo(() => {
    const map = new Map<string, number>();
    for (const day of days) {
      if (day.city_id && !map.has(day.city_id.toLowerCase())) map.set(day.city_id.toLowerCase(), day.day_number);
    }
    return map;
  }, [days]);

  const sectionFlash = (key: string) => flashingSections.has(key);

  return (
    <div className={cn("mx-auto flex w-full max-w-5xl flex-col gap-12 px-4 py-8 sm:px-6", className)}>
      {/* Actions sit in their own right-aligned row above the hero so the
          title card always spans the full column width and stays aligned to
          it — the old side-by-side row squeezed the hero and pushed the
          buttons out of line with its top edge. */}
      <div className="flex flex-col gap-4">
        {headerActions && <div className="flex justify-end">{headerActions}</div>}
        {plan.at_a_glance && <PlanHero atAGlance={plan.at_a_glance} ledger={plan.ledger} />}
      </div>

      {citySequence.length > 0 && (
        // The map owns its own day filter: tapping a day button pans/zooms
        // the map to that day's city (route-map.tsx's day-focus effect),
        // rather than scrolling the reader down to the itinerary. Tapping a
        // numbered pin still jumps to that city's day — the documented
        // "pin → day" affordance (phase-7 §4.4).
        <RouteMapLazy
          citySequence={citySequence}
          days={days.map((d) => ({ day_number: d.day_number, city_id: d.city_id }))}
          onCityClick={(cityName) => {
            const day = cityToDayNumber.get(cityName.toLowerCase());
            if (day) scrollToDay(day);
          }}
        />
      )}

      {plan.reasoning && (
        <div className={cn("rounded-[var(--radius-hero)] transition-shadow duration-700", sectionFlash("reasoning") && "ring-2 ring-marigold-500")}>
          <WhyThisPlan reasoning={plan.reasoning} />
        </div>
      )}

      {days.length > 0 && (
        <section aria-labelledby="days-heading" className="flex flex-col gap-6 lg:flex-row lg:items-start lg:gap-8">
          <DayNav dayNumbers={dayNumbers} activeDay={activeDay} onSelect={scrollToDay} />
          <div className="min-w-0 flex-1">
            <h2 id="days-heading" className="sr-only">
              Day by day
            </h2>
            <div className="flex flex-col gap-6">
              {days.map((day) => (
                <div
                  key={day.day_number}
                  ref={registerRef(day.day_number)}
                  className={cn(
                    "scroll-mt-24 rounded-[var(--radius-hero)] transition-shadow duration-700",
                    flashingDays.has(day.day_number) && "ring-2 ring-marigold-500 ring-offset-2 ring-offset-surface-page",
                  )}
                >
                  <DayCard day={day} />
                </div>
              ))}
            </div>
          </div>
        </section>
      )}

      {plan.stays && plan.stays.length > 0 && (
        <section
          aria-labelledby="stays-heading"
          className={cn("rounded-[var(--radius-hero)] transition-shadow duration-700", sectionFlash("stays") && "ring-2 ring-marigold-500")}
        >
          <SectionHeading id="stays-heading">Stays</SectionHeading>
          <div className="mt-4 flex flex-col gap-6">
            {plan.stays.map((stay, i) => (
              <StayCard key={`${stay.city}-${i}`} stay={stay} />
            ))}
          </div>
        </section>
      )}

      {plan.logistics && (
        <section
          aria-labelledby="logistics-heading"
          className={cn("rounded-[var(--radius-hero)] transition-shadow duration-700", sectionFlash("logistics") && "ring-2 ring-marigold-500")}
        >
          <SectionHeading id="logistics-heading">Logistics dossier</SectionHeading>
          <div className="mt-4 flex flex-col gap-6">
            {plan.logistics.legs && plan.logistics.legs.length > 0 && (
              <ul className="flex flex-col gap-3">
                {plan.logistics.legs.map((leg, i) => (
                  <li key={i} className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-small font-semibold text-fg-primary">
                        {leg.mode.replace(/_/g, " ")}
                        {leg.operator ? ` · ${leg.operator}` : ""}
                      </p>
                      <VerificationBadge verification={leg.verification} />
                    </div>
                    <p className="mt-1 flex flex-wrap gap-x-4 text-small text-fg-secondary">
                      {leg.duration && <span>{leg.duration}</span>}
                      {leg.cost && <span>{leg.cost}</span>}
                    </p>
                    {leg.booking_window_warning && <p className="mt-1 text-caption text-status-flag">{leg.booking_window_warning}</p>}
                    <WhyExpandable meta={leg} id={`leg-${i}`} className="mt-2" />
                  </li>
                ))}
              </ul>
            )}

            {plan.logistics.booking_checklist && plan.logistics.booking_checklist.length > 0 && (
              <div>
                <p className="text-caption font-semibold uppercase tracking-wide text-fg-tertiary">Booking checklist, by deadline</p>
                <ul className="mt-2 flex flex-col gap-2">
                  {[...plan.logistics.booking_checklist]
                    .sort((a, b) => (a.deadline ?? "9999").localeCompare(b.deadline ?? "9999"))
                    .map((item, i) => (
                      <ChecklistItem key={i} item={item} />
                    ))}
                </ul>
              </div>
            )}

            {plan.logistics.car_with_driver_guidance && <p className="text-small text-fg-secondary">{plan.logistics.car_with_driver_guidance}</p>}
            <WhyExpandable meta={plan.logistics} id="logistics-rationale" />
          </div>
        </section>
      )}

      {plan.ledger && (
        <section
          aria-labelledby="budget-heading"
          className={cn("rounded-[var(--radius-hero)] transition-shadow duration-700", sectionFlash("ledger") && "ring-2 ring-marigold-500")}
        >
          <SectionHeading id="budget-heading">Budget ledger</SectionHeading>
          <div className="mt-4">
            <LedgerTable ledger={plan.ledger} />
          </div>
        </section>
      )}

      {plan.practical && (
        <section
          aria-labelledby="practical-heading"
          className={cn("rounded-[var(--radius-hero)] transition-shadow duration-700", sectionFlash("practical") && "ring-2 ring-marigold-500")}
        >
          <SectionHeading id="practical-heading">
            <span className="inline-flex items-center gap-2">
              <Luggage className="h-5 w-5 text-indigo-700" aria-hidden="true" />
              Practical companion
            </span>
          </SectionHeading>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            {plan.practical.packing_list && plan.practical.packing_list.length > 0 && (
              <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                <p className="text-caption font-semibold text-fg-tertiary">Packing list</p>
                <ul className="mt-1 list-inside list-disc text-small text-fg-secondary">
                  {plan.practical.packing_list.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            {plan.practical.weather_outlook && (
              <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                <p className="text-caption font-semibold text-fg-tertiary">Weather outlook</p>
                <p className="mt-1 text-small text-fg-secondary">{plan.practical.weather_outlook}</p>
              </div>
            )}
            {plan.practical.cultural_etiquette && (
              <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                <p className="text-caption font-semibold text-fg-tertiary">Cultural etiquette</p>
                <p className="mt-1 text-small text-fg-secondary">{plan.practical.cultural_etiquette}</p>
              </div>
            )}
            {plan.practical.sim_atms_tipping && (
              <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                <p className="text-caption font-semibold text-fg-tertiary">SIM, ATMs & tipping</p>
                <p className="mt-1 text-small text-fg-secondary">{plan.practical.sim_atms_tipping}</p>
              </div>
            )}
            {plan.practical.scam_warnings && plan.practical.scam_warnings.length > 0 && (
              <div className="rounded-[var(--radius-card)] border border-status-flag/30 bg-status-flag/10 p-4">
                <p className="inline-flex items-center gap-1.5 text-caption font-semibold text-status-flag">
                  <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                  Scam warnings
                </p>
                <ul className="mt-1 list-inside list-disc text-small text-fg-secondary">
                  {plan.practical.scam_warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
            {plan.practical.safety_notes && (
              <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                <p className="text-caption font-semibold text-fg-tertiary">Safety notes</p>
                <p className="mt-1 text-small text-fg-secondary">{plan.practical.safety_notes}</p>
              </div>
            )}
            {plan.practical.emergency_contacts && plan.practical.emergency_contacts.length > 0 && (
              <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                <p className="inline-flex items-center gap-1.5 text-caption font-semibold text-fg-tertiary">
                  <PhoneCall className="h-3.5 w-3.5" aria-hidden="true" />
                  Emergency contacts
                </p>
                <ul className="mt-1 text-small text-fg-secondary">
                  {plan.practical.emergency_contacts.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </ul>
              </div>
            )}
            {plan.practical.key_phrases && plan.practical.key_phrases.length > 0 && (
              <div className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
                <p className="text-caption font-semibold text-fg-tertiary">Key phrases</p>
                <ul className="mt-1 text-small text-fg-secondary">
                  {plan.practical.key_phrases.map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          <WhyExpandable meta={plan.practical} id="practical-rationale" className="mt-3" />
        </section>
      )}

      {plan.contingencies && (
        <section
          aria-labelledby="contingencies-heading"
          className={cn("rounded-[var(--radius-hero)] transition-shadow duration-700", sectionFlash("contingencies") && "ring-2 ring-marigold-500")}
        >
          <SectionHeading id="contingencies-heading">
            <span className="inline-flex items-center gap-2">
              <CloudRain className="h-5 w-5 text-indigo-700" aria-hidden="true" />
              Contingencies
            </span>
          </SectionHeading>
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            {plan.contingencies.rain_day_alternates && plan.contingencies.rain_day_alternates.length > 0 && (
              <div>
                <p className="text-caption font-semibold text-fg-tertiary">If it rains</p>
                <ul className="mt-1 list-inside list-disc text-small text-fg-secondary">
                  {plan.contingencies.rain_day_alternates.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              </div>
            )}
            {plan.contingencies.delay_fallbacks && plan.contingencies.delay_fallbacks.length > 0 && (
              <div>
                <p className="text-caption font-semibold text-fg-tertiary">If something&apos;s delayed</p>
                <ul className="mt-1 list-inside list-disc text-small text-fg-secondary">
                  {plan.contingencies.delay_fallbacks.map((d) => (
                    <li key={d}>{d}</li>
                  ))}
                </ul>
              </div>
            )}
            {plan.contingencies.sick_day_slack && (
              <div>
                <p className="text-caption font-semibold text-fg-tertiary">If someone&apos;s not up for it</p>
                <p className="mt-1 text-small text-fg-secondary">{plan.contingencies.sick_day_slack}</p>
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
