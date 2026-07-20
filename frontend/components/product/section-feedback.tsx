"use client";

import * as React from "react";
import { ThumbsUp, ThumbsDown } from "lucide-react";
import { postFeedback } from "@/lib/api";
import { cn } from "@/lib/utils";

export interface SectionFeedbackProps {
  tripId: string;
  section: string;
  label?: string;
  className?: string;
}

/**
 * Phase 8 §4.4: "plan-quality telemetry hooks (thumbs per section)" — the
 * frontend affordance for `POST /feedback`, feeding the admin panel's
 * feedback-by-section table. One vote per mount (no toggling/undo modeled
 * server-side yet), which is enough to prove the whole pipe end to end.
 */
export function SectionFeedback({ tripId, section, label = "Was this helpful?", className }: SectionFeedbackProps) {
  const [rating, setRating] = React.useState<"up" | "down" | null>(null);

  const vote = async (value: "up" | "down") => {
    if (rating) return;
    setRating(value);
    try {
      await postFeedback(tripId, section, value);
    } catch {
      // Telemetry, not a critical path -- a failed vote just doesn't count.
    }
  };

  return (
    <div className={cn("flex items-center gap-2 text-caption text-fg-tertiary", className)}>
      {rating ? (
        <span>Thanks for the feedback.</span>
      ) : (
        <>
          <span>{label}</span>
          <button
            type="button"
            onClick={() => vote("up")}
            aria-label={`${section}: helpful`}
            className="rounded-full p-1 hover:bg-surface-sunken"
          >
            <ThumbsUp className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => vote("down")}
            aria-label={`${section}: not helpful`}
            className="rounded-full p-1 hover:bg-surface-sunken"
          >
            <ThumbsDown className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </>
      )}
    </div>
  );
}
