import type { PlanDocument } from "@/lib/types/plan";

/**
 * Phase 9 §4.4: "trimmed read-only plan view" for the public SEO sample
 * itinerary pages -- deliberately NOT `PlanDocumentView` (the full
 * interactive component used on /trip and /s/[token]). A real Lighthouse
 * run against that full component on this route measured ~6s of blocking
 * time and 59/100 performance (map library, export menu, personality-card
 * canvas work, and SSE plumbing all bundled in for a page that only ever
 * needs to render static text) -- comfortably below the phase's own >=85
 * gate. This is a plain server component: no client JS, no heavy
 * dependencies, just the plan's content.
 */
export function TrimmedItineraryView({ plan }: { plan: PlanDocument }) {
  const glance = plan.at_a_glance;
  const days = plan.days ?? [];
  const stays = plan.stays ?? [];
  const ledger = plan.ledger;

  return (
    <article className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
      {glance?.trip_theme && <p className="text-body italic text-fg-secondary">{glance.trip_theme}</p>}
      {glance?.city_sequence && glance.city_sequence.length > 0 && (
        <p className="mt-2 text-small text-fg-tertiary">{glance.city_sequence.join(" → ")}</p>
      )}

      <div className="mt-8 flex flex-col gap-8">
        {days.map((day) => (
          <section key={day.day_number} className="border-t border-border-subtle pt-6">
            <h2 className="text-h3 text-fg-primary">
              Day {day.day_number}
              {day.theme ? `: ${day.theme}` : ""}
            </h2>
            {day.rationale && <p className="mt-2 text-small text-fg-secondary">{day.rationale}</p>}
            {day.activities && day.activities.length > 0 && (
              <ul className="mt-4 flex flex-col gap-2">
                {day.activities
                  .filter((a) => !a.name.startsWith("Free time"))
                  .map((activity) => (
                    <li key={activity.name} className="text-small text-fg-primary">
                      <span className="font-medium">{activity.name}</span>
                      {activity.time_block && (
                        <span className="text-fg-tertiary"> · {activity.time_block}</span>
                      )}
                    </li>
                  ))}
              </ul>
            )}
            {day.meals && day.meals.length > 0 && (
              <p className="mt-3 text-caption text-fg-tertiary">
                Meals: {day.meals.map((m) => m.restaurant_name).join(", ")}
              </p>
            )}
          </section>
        ))}
      </div>

      {stays.length > 0 && (
        <section className="mt-10 border-t border-border-subtle pt-6">
          <h2 className="text-h3 text-fg-primary">Where to stay</h2>
          <ul className="mt-4 flex flex-col gap-3">
            {stays.map((stay) => (
              <li key={`${stay.city}-${stay.primary_stay}`} className="text-small">
                <span className="font-medium text-fg-primary">{stay.primary_stay}</span>
                <span className="text-fg-tertiary"> — {stay.city}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {ledger?.categories && ledger.categories.length > 0 && (
        <section className="mt-10 border-t border-border-subtle pt-6">
          <h2 className="text-h3 text-fg-primary">Estimated budget</h2>
          <ul className="mt-4 flex flex-col gap-1">
            {ledger.categories.map((c) => (
              <li key={c.category} className="flex justify-between text-small text-fg-secondary">
                <span>{c.category}</span>
                <span>₹{c.amount.toLocaleString("en-IN")}</span>
              </li>
            ))}
            <li className="mt-2 flex justify-between border-t border-border-subtle pt-2 text-small font-medium text-fg-primary">
              <span>Total (estimated)</span>
              <span>₹{ledger.total_estimated.toLocaleString("en-IN")}</span>
            </li>
          </ul>
        </section>
      )}
    </article>
  );
}
