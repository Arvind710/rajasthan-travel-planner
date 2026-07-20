"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArchFrame } from "@/components/ui/arch-frame";
import { LandingHeroImage } from "@/components/product/landing-hero-image";
import { PromptComposer, PersonaChipRow } from "@/components/product/prompt-composer";
import { startTrip } from "@/lib/trip-actions";
import { RateLimitError } from "@/lib/api";
import { DeleteAccountDataButton } from "@/components/product/delete-my-data";

/**
 * The landing / intake screen (phase-7 §4.1) — one cinematic prompt box,
 * zero nav clutter. `POST /trips` (or its fixture-mode equivalent) then
 * routes to `/trip/[id]`, which drives clarify → generation theatre → plan
 * document from there.
 */
export default function Home() {
  const router = useRouter();
  const [message, setMessage] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const appendStarter = (starterText: string) => {
    setMessage((current) => {
      const trimmed = current.trim();
      if (!trimmed) return starterText;
      if (trimmed.includes(starterText)) return current;
      return `${current.replace(/\s+$/, "")} ${starterText}`;
    });
  };

  const handleSubmit = async () => {
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const { tripId } = await startTrip(message.trim());
      router.push(`/trip/${tripId}`);
    } catch (err) {
      // EC-I-06: a legitimate user (e.g. a family planning session) hitting
      // the trip-creation rate limit gets warm, specific copy — not the
      // same generic failure message as an actual outage.
      setError(
        err instanceof RateLimitError
          ? err.message
          : "We couldn't start planning just now — please try again in a moment.",
      );
      setSubmitting(false);
    }
  };

  return (
    <main className="relative isolate flex min-h-screen flex-col overflow-hidden bg-surface-page">
      <LandingHeroImage className="absolute inset-0" objectPosition="center 30%" />
      {/* Scrim so the headline/composer stay readable over the artwork. */}
      <div
        aria-hidden="true"
        className="absolute inset-0 bg-[linear-gradient(180deg,rgba(33,29,23,0.35)_0%,rgba(33,29,23,0.15)_38%,var(--surface-page)_92%)]"
      />

      <header className="relative z-10 flex items-center justify-between px-4 py-5 sm:px-8">
        <span className="text-small font-semibold uppercase tracking-widest text-fg-inverse drop-shadow-sm">Rajasthan Trip Planner</span>
        <a href="#how-it-works" className="text-caption font-medium text-fg-inverse underline underline-offset-4 drop-shadow-sm">
          How it works
        </a>
      </header>

      <div className="relative z-10 flex flex-1 flex-col justify-end gap-6 px-4 pb-10 sm:px-8 lg:flex-row lg:items-end lg:justify-between lg:gap-12 lg:pb-16">
        <div className="flex w-full min-w-0 max-w-2xl flex-col gap-5">
          <h1 className="text-display min-w-0 text-fg-inverse drop-shadow-[0_2px_12px_rgba(33,29,23,0.55)]">
            Tell us about your trip — in your own words.
          </h1>
          <p className="max-w-lg text-body text-fg-inverse/90 drop-shadow-sm">
            One prompt, any language. We&apos;ll ask only what actually changes the plan, then show you exactly why every
            recommendation is what it is.
          </p>

          <PromptComposer value={message} onChange={setMessage} onSubmit={handleSubmit} disabled={submitting} />
          {error && (
            <p role="alert" className="text-small font-medium text-fg-inverse">
              {error}
            </p>
          )}
          <PersonaChipRow onAppend={appendStarter} disabled={submitting} />
        </div>

        <ArchFrame
          src="/landing-hero.svg"
          alt=""
          priority
          className="hidden aspect-[3/4] w-64 flex-none shadow-[var(--shadow-soft-2)] lg:block"
        />
      </div>

      <section id="how-it-works" className="relative z-10 bg-surface-page px-4 py-16 sm:px-8">
        <div className="mx-auto flex max-w-3xl flex-col gap-6 text-center">
          <h2 className="text-h1 text-fg-primary">How it works</h2>
          <ol className="grid gap-4 text-left text-small text-fg-secondary sm:grid-cols-3">
            <li className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
              <span className="text-caption font-semibold uppercase tracking-wide text-indigo-700">1. Tell us</span>
              <p className="mt-1">Write your trip in plain language — dates, budget, taste, whatever you already know.</p>
            </li>
            <li className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
              <span className="text-caption font-semibold uppercase tracking-wide text-indigo-700">2. A few questions</span>
              <p className="mt-1">Only what materially changes the plan — never a 20-field form. &quot;You decide&quot; always works.</p>
            </li>
            <li className="rounded-[var(--radius-card)] border border-border-subtle bg-surface-raised p-4">
              <span className="text-caption font-semibold uppercase tracking-wide text-indigo-700">3. Watch it build</span>
              <p className="mt-1">Agents work in the open, then your plan arrives with the reasoning behind every pick.</p>
            </li>
          </ol>
          {/* The gallery route 404s in production unless explicitly enabled —
              don't advertise a dead link on the public landing page. */}
          {process.env.NEXT_PUBLIC_ENABLE_GALLERY === "true" && (
            <Link href="/dev/gallery" className="text-caption text-fg-tertiary underline underline-offset-4 hover:text-fg-link">
              See the design system
            </Link>
          )}
        </div>
      </section>

      <footer className="relative z-10 flex flex-wrap items-center justify-center gap-4 border-t border-border-subtle bg-surface-page px-4 py-6 text-caption text-fg-tertiary sm:px-8">
        <Link href="/trips" className="underline underline-offset-4 hover:text-fg-link">
          My Trips
        </Link>
        <span aria-hidden="true">·</span>
        <Link href="/itineraries" className="underline underline-offset-4 hover:text-fg-link">
          Sample Itineraries
        </Link>
        <span aria-hidden="true">·</span>
        <DeleteAccountDataButton className="underline underline-offset-4 hover:text-fg-link" />
        <span aria-hidden="true">·</span>
        <Link href="/privacy" className="underline underline-offset-4 hover:text-fg-link">
          Privacy
        </Link>
        <span aria-hidden="true">·</span>
        <Link href="/affiliate-disclosure" className="underline underline-offset-4 hover:text-fg-link">
          Affiliate Disclosure
        </Link>
      </footer>
    </main>
  );
}
