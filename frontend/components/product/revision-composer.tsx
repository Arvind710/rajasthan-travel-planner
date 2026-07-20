"use client";

import * as React from "react";
import { Send } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { QuickTapChip } from "@/components/product/quick-tap-chip";
import { sendTripMessage } from "@/lib/trip-actions";
import { cn } from "@/lib/utils";

const QUICK_ACTIONS = [
  { label: "Cheaper", phrase: "Find a cheaper option for the priciest stay in the plan." },
  { label: "Lazier", phrase: "Make the plan lazier — fewer activities per day, more rest." },
  { label: "More offbeat", phrase: "Swap one iconic stop for something more offbeat." },
] as const;

/** Booking-intent keywords — a revision-chat non-goal (EC-J-12, problem-statement §3 Non-Goals). This product plans; it never books or handles payment, and no payment UI exists anywhere in the app. */
const BOOKING_INTENT = /\b(book (this|it|now|for me)|pay (for|now)|purchase|reserve (this|it) for me|charge my card|checkout)\b/i;

export interface RevisionComposerProps {
  tripId: string;
  /** Fixture mode only: plays a scripted revision reply through the SSE pump. */
  onFixtureRevision?: () => void;
  onSubmitted?: () => void;
  className?: string;
}

/** The persistent revision-chat composer docked under the plan (phase-7 §4.7, problem-statement §6.4). */
export function RevisionComposer({ tripId, onFixtureRevision, onSubmitted, className }: RevisionComposerProps) {
  const [message, setMessage] = React.useState("");
  const [nonGoalNotice, setNonGoalNotice] = React.useState<string | null>(null);
  const [sending, setSending] = React.useState(false);

  const submit = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || sending) return;

    if (BOOKING_INTENT.test(trimmed)) {
      setNonGoalNotice(
        "We plan and recommend, but we don't handle bookings or payments — every stay, ticket, and transfer above links straight to where you can book it yourself.",
      );
      setMessage("");
      return;
    }

    setNonGoalNotice(null);
    setSending(true);
    try {
      await sendTripMessage(tripId, trimmed);
      onFixtureRevision?.();
      onSubmitted?.();
      setMessage("");
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void submit(message);
  };

  return (
    <div className={cn("sticky bottom-0 z-20 border-t border-border-subtle bg-surface-page/95 backdrop-blur", className)}>
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-2 px-4 py-3 sm:px-6">
        {nonGoalNotice && (
          <p role="status" className="rounded-[var(--radius-control)] bg-surface-sunken px-3 py-2 text-caption text-fg-secondary">
            {nonGoalNotice}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          {QUICK_ACTIONS.map((action) => (
            <QuickTapChip key={action.label} label={action.label} disabled={sending} onSelectedChange={() => void submit(action.phrase)} />
          ))}
        </div>
        <form onSubmit={handleSubmit} className="flex items-center gap-2">
          <label htmlFor="revision-composer-input" className="sr-only">
            Ask for a change — e.g. &quot;swap day 2 afternoon&quot; or &quot;cheaper hotel in Udaipur&quot;
          </label>
          <Input
            id="revision-composer-input"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Ask for a change — &quot;swap day 2 afternoon&quot;, &quot;cheaper hotel in Udaipur&quot;…"
            disabled={sending}
          />
          <Button type="submit" size="md" disabled={sending || !message.trim()} aria-label="Send revision">
            <Send className="h-4 w-4" aria-hidden="true" />
          </Button>
        </form>
      </div>
    </div>
  );
}
