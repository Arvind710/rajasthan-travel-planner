"use client";

import * as React from "react";
import Link from "next/link";
import { useAuthSession } from "@/lib/use-auth-session";
import { listMyTrips } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { AuthSheet } from "@/components/product/auth-sheet";

/**
 * Phase 8 §4.3: "My Trips" — route protection means "only ever shows this
 * account's own trips," not "blocks guests from planning" (that guardrail
 * lives entirely outside this route: nothing on the landing/intake path
 * links here or requires it).
 */
export default function MyTripsPage() {
  const { session, isAuthConfigured } = useAuthSession();
  const [trips, setTrips] = React.useState<{ tripId: string; createdAt: string }[] | null>(null);
  const [authOpen, setAuthOpen] = React.useState(false);

  React.useEffect(() => {
    if (!session) return;
    listMyTrips(session.accessToken).then(setTrips).catch(() => setTrips([]));
  }, [session]);

  return (
    <main className="mx-auto min-h-screen max-w-3xl px-4 py-10 sm:px-6">
      <h1 className="text-h1 text-fg-primary">My Trips</h1>

      {!isAuthConfigured && (
        <p className="mt-4 text-small text-fg-tertiary">Account sign-in isn&apos;t configured on this deployment yet.</p>
      )}

      {isAuthConfigured && !session && (
        <div className="mt-4 flex flex-col gap-3">
          <p className="text-small text-fg-tertiary">Sign in to see trips you&apos;ve saved.</p>
          <Button onClick={() => setAuthOpen(true)} className="w-fit">
            Sign in
          </Button>
          <AuthSheet open={authOpen} onOpenChange={setAuthOpen} />
        </div>
      )}

      {session && trips === null && <p className="mt-4 text-small text-fg-tertiary">Loading…</p>}

      {session && trips !== null && trips.length === 0 && (
        <p className="mt-4 text-small text-fg-tertiary">
          No saved trips yet. <Link href="/" className="underline underline-offset-4">Plan one</Link> and save it once
          it&apos;s ready.
        </p>
      )}

      {session && trips !== null && trips.length > 0 && (
        <ul className="mt-6 flex flex-col gap-2">
          {trips.map((t) => (
            <li key={t.tripId}>
              <Link
                href={`/trip/${t.tripId}`}
                className="block rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised px-4 py-3 text-small text-fg-primary hover:bg-surface-sunken"
              >
                Trip {t.tripId.slice(0, 8)} <span className="text-caption text-fg-tertiary">— {new Date(t.createdAt).toLocaleDateString()}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
