"use client";

import * as React from "react";
import { Slider } from "@/components/ui/slider";
import { cn } from "@/lib/utils";

export interface TasteDialSliderProps {
  label: string;
  /** Pole at value 0. Dial polarity is contract-wide — see CLAUDE.md. */
  poleZeroLabel: string;
  /** Pole at value 10. */
  poleTenLabel: string;
  value: number;
  onValueChange: (value: number) => void;
  disabled?: boolean;
  className?: string;
}

/** A 0–10 taste dial with labelled poles (e.g. luxury 0 ↔ authenticity 10). */
export function TasteDialSlider({
  label,
  poleZeroLabel,
  poleTenLabel,
  value,
  onValueChange,
  disabled,
  className,
}: TasteDialSliderProps) {
  const id = React.useId();

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <div className="flex items-center justify-between">
        <label htmlFor={id} className="text-small font-medium text-fg-primary">
          {label}
        </label>
        <span className="text-caption tabular-nums text-fg-tertiary">{value}/10</span>
      </div>
      <Slider
        id={id}
        min={0}
        max={10}
        step={1}
        value={[value]}
        onValueChange={([v]) => onValueChange(v)}
        disabled={disabled}
        aria-label={label}
        aria-valuetext={`${value} of 10, closer to ${value <= 5 ? poleZeroLabel : poleTenLabel}`}
      />
      <div className="flex justify-between text-caption text-fg-tertiary">
        <span>{poleZeroLabel}</span>
        <span>{poleTenLabel}</span>
      </div>
    </div>
  );
}
