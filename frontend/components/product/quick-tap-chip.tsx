"use client";

import * as React from "react";
import { Check } from "lucide-react";
import { cn } from "@/lib/utils";

export interface QuickTapChipProps {
  label: string;
  selected?: boolean;
  onSelectedChange?: (selected: boolean) => void;
  disabled?: boolean;
  icon?: React.ReactNode;
}

/** A single tappable chip — persona/interest/clarify-answer selection. */
export function QuickTapChip({ label, selected = false, onSelectedChange, disabled, icon }: QuickTapChipProps) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={selected}
      disabled={disabled}
      onClick={() => onSelectedChange?.(!selected)}
      className={cn(
        "inline-flex min-h-11 items-center gap-1.5 rounded-full border px-4 py-2 text-small font-medium transition-colors duration-150",
        "focus-visible:outline-none",
        selected
          ? "border-indigo-700 bg-indigo-700 text-fg-inverse"
          : "border-border-default bg-surface-raised text-fg-primary hover:bg-surface-sunken",
        disabled && "cursor-not-allowed opacity-50",
      )}
    >
      {selected ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : icon}
      {label}
    </button>
  );
}

export interface QuickTapChipGroupProps {
  options: string[];
  value: string[];
  onChange: (value: string[]) => void;
  multiple?: boolean;
  "aria-label": string;
}

/** Multi- or single-select group of QuickTapChips, keyboard-navigable via native tab order. */
export function QuickTapChipGroup({
  options,
  value,
  onChange,
  multiple = true,
  ...rest
}: QuickTapChipGroupProps) {
  const toggle = (opt: string) => {
    if (multiple) {
      onChange(value.includes(opt) ? value.filter((v) => v !== opt) : [...value, opt]);
    } else {
      onChange(value.includes(opt) ? [] : [opt]);
    }
  };

  return (
    <div role="group" aria-label={rest["aria-label"]} className="flex flex-wrap gap-2">
      {options.map((opt) => (
        <QuickTapChip key={opt} label={opt} selected={value.includes(opt)} onSelectedChange={() => toggle(opt)} />
      ))}
    </div>
  );
}
