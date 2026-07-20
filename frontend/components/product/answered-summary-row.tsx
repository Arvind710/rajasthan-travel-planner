"use client";

import * as React from "react";
import { Pencil, Sparkle } from "lucide-react";
import { cn } from "@/lib/utils";

export interface AnsweredSummaryRowProps {
  questionText: string;
  answerLabel: string;
  /** True for inferred-value confirmations ("We're assuming... correct?") — a softer, checkmark-style row rather than a Q&A row. */
  isConfirmation?: boolean;
  editable?: boolean;
  onEdit?: () => void;
  className?: string;
}

/** A clarify question collapsed to a compact, editable-until-freeze row (phase-7 §4.2). */
export function AnsweredSummaryRow({ questionText, answerLabel, isConfirmation, editable = true, onEdit, className }: AnsweredSummaryRowProps) {
  return (
    <div
      className={cn(
        "flex items-center justify-between gap-3 rounded-[var(--radius-control)] border border-border-subtle bg-surface-raised px-4 py-3",
        className,
      )}
    >
      <div className="min-w-0 flex-1">
        <p className="flex items-center gap-1.5 text-caption text-fg-tertiary">
          {isConfirmation && <Sparkle className="h-3 w-3 text-status-verified" aria-hidden="true" />}
          {questionText}
        </p>
        <p className="truncate text-small font-medium text-fg-primary">{answerLabel}</p>
      </div>
      {editable && (
        <button
          type="button"
          onClick={onEdit}
          className="inline-flex h-11 flex-none items-center gap-1 rounded-[var(--radius-control)] px-2 text-caption font-medium text-fg-link hover:bg-surface-sunken focus-visible:outline-none"
        >
          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
          Edit
        </button>
      )}
    </div>
  );
}
