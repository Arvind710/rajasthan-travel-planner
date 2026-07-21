"use client";

import * as React from "react";
import { Send } from "lucide-react";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { QuickTapChip } from "@/components/product/quick-tap-chip";
import { ROTATING_PLACEHOLDERS, PERSONA_CHIPS } from "@/lib/persona-chips";
import { cn } from "@/lib/utils";

const ROTATE_MS = 4000;

export interface PromptComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  disabled?: boolean;
  className?: string;
}

/** The landing screen's single large prompt box, with rotating placeholder examples (paused on focus) — phase-7 §4.1. */
export function PromptComposer({ value, onChange, onSubmit, disabled, className }: PromptComposerProps) {
  const [placeholderIndex, setPlaceholderIndex] = React.useState(0);
  const [focused, setFocused] = React.useState(false);
  const textId = React.useId();

  React.useEffect(() => {
    if (focused) return;
    const interval = window.setInterval(() => {
      setPlaceholderIndex((i) => (i + 1) % ROTATING_PLACEHOLDERS.length);
    }, ROTATE_MS);
    return () => window.clearInterval(interval);
  }, [focused]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!value.trim() || disabled) return;
    onSubmit();
  };

  return (
    <form onSubmit={handleSubmit} className={cn("flex w-full flex-col gap-3", className)}>
      <label htmlFor={textId} className="sr-only">
        Tell us about your trip — in your own words
      </label>
      <div className="relative">
        <Textarea
          id={textId}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          placeholder={ROTATING_PLACEHOLDERS[placeholderIndex]}
          disabled={disabled}
          rows={4}
          className="min-h-32 bg-surface-raised/95 text-body shadow-[var(--shadow-soft-2)] backdrop-blur-sm placeholder:opacity-60"
        />
        <Button
          type="submit"
          size="md"
          disabled={disabled || !value.trim()}
          className="absolute bottom-3 right-3"
        >
          <Send className="h-4 w-4" aria-hidden="true" />
          Plan my trip
        </Button>
      </div>
    </form>
  );
}

export interface PersonaChipRowProps {
  onAppend: (starterText: string) => void;
  disabled?: boolean;
  className?: string;
}

/** Persona quick-tap chips that append starter text to whatever's already typed, never replace it (phase-7 §4.1). */
export function PersonaChipRow({ onAppend, disabled, className }: PersonaChipRowProps) {
  return (
    <div role="group" aria-label="Or start from a persona" className={cn("flex flex-wrap gap-2", className)}>
      {PERSONA_CHIPS.map((chip) => (
        <QuickTapChip key={chip.id} label={chip.label} disabled={disabled} onSelectedChange={() => onAppend(chip.starterText)} />
      ))}
    </div>
  );
}
