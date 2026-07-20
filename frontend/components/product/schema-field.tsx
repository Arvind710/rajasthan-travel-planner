"use client";

import * as React from "react";
import type { FieldDescriptor } from "@/lib/schema-form";
import { Input } from "@/components/ui/input";
import { TasteDialSlider } from "@/components/product/taste-dial-slider";
import { QuickTapChipGroup } from "@/components/product/quick-tap-chip";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export interface SchemaFieldProps {
  field: FieldDescriptor;
  value: unknown;
  provenance: "explicit" | "inferred" | "unknown";
  onChange: (value: unknown) => void;
  disabled?: boolean;
  className?: string;
}

const PROVENANCE_LABEL: Record<SchemaFieldProps["provenance"], string> = {
  explicit: "You told us",
  inferred: "Inferred",
  unknown: "Not set",
};

/**
 * Generic, kind-driven field renderer for the structured detail panel
 * (phase-7 §4.6). Every `FieldKind` `lib/schema-form.ts` can produce has a
 * branch here, including a generic fallback for anything it can't classify
 * — the acceptance criterion is that a *new* backend field still renders
 * usably without touching this file, not that every field looks bespoke.
 */
export function SchemaField({ field, value, provenance, onChange, disabled, className }: SchemaFieldProps) {
  const fieldId = React.useId();

  const header = (
    <div className="flex items-center justify-between gap-2">
      <label htmlFor={fieldId} className="text-small font-medium text-fg-primary">
        {field.title}
      </label>
      <Badge variant={provenance === "explicit" ? "verified" : "neutral"}>{PROVENANCE_LABEL[provenance]}</Badge>
    </div>
  );

  if (field.kind === "dial") {
    return (
      <div className={cn("flex flex-col gap-1", className)}>
        <div className="flex items-center justify-between">
          <span className="text-caption text-fg-tertiary" />
          <Badge variant={provenance === "explicit" ? "verified" : "neutral"}>{PROVENANCE_LABEL[provenance]}</Badge>
        </div>
        <TasteDialSlider
          label={field.title}
          poleZeroLabel={field.poleZeroLabel ?? "0"}
          poleTenLabel={field.poleTenLabel ?? "10"}
          value={typeof value === "number" ? value : 5}
          onValueChange={(v) => onChange(v)}
          disabled={disabled}
        />
      </div>
    );
  }

  if (field.kind === "enum-single" || field.kind === "enum-multi") {
    const selected = field.kind === "enum-multi" ? (Array.isArray(value) ? value.map(String) : []) : value ? [String(value)] : [];
    return (
      <div className={cn("flex flex-col gap-2", className)}>
        {header}
        <QuickTapChipGroup
          options={field.enumOptions ?? []}
          value={selected}
          multiple={field.kind === "enum-multi"}
          onChange={(next) => onChange(field.kind === "enum-multi" ? next : (next[0] ?? null))}
          aria-label={field.title}
        />
      </div>
    );
  }

  if (field.kind === "boolean") {
    const selected = value === true ? ["Yes"] : value === false ? ["No"] : [];
    return (
      <div className={cn("flex flex-col gap-2", className)}>
        {header}
        <QuickTapChipGroup
          options={["Yes", "No"]}
          value={selected}
          multiple={false}
          onChange={(next) => onChange(next[0] === "Yes")}
          aria-label={field.title}
        />
      </div>
    );
  }

  if (field.kind === "number") {
    return (
      <div className={cn("flex flex-col gap-2", className)}>
        {header}
        <Input
          id={fieldId}
          type="number"
          min={field.min}
          max={field.max}
          value={typeof value === "number" ? value : ""}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
        />
      </div>
    );
  }

  if (field.kind === "string-list") {
    const listValue = Array.isArray(value) ? value.join(", ") : "";
    return (
      <div className={cn("flex flex-col gap-2", className)}>
        {header}
        <Input
          id={fieldId}
          value={listValue}
          disabled={disabled}
          placeholder="Comma-separated"
          onChange={(e) =>
            onChange(
              e.target.value
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean),
            )
          }
        />
      </div>
    );
  }

  if (field.kind === "text") {
    return (
      <div className={cn("flex flex-col gap-2", className)}>
        {header}
        <Input id={fieldId} value={typeof value === "string" ? value : ""} disabled={disabled} onChange={(e) => onChange(e.target.value || null)} />
      </div>
    );
  }

  // "dict-number" and "unknown" — generic JSON fallback so an unclassifiable
  // or new dict-shaped field still surfaces (read + edit) rather than being
  // silently dropped.
  const asJson = value === null || value === undefined ? "" : JSON.stringify(value);
  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {header}
      <Input
        id={fieldId}
        value={asJson}
        disabled={disabled}
        placeholder="{}"
        onChange={(e) => {
          try {
            onChange(e.target.value.trim() === "" ? null : JSON.parse(e.target.value));
          } catch {
            /* invalid JSON mid-typing — ignore until it parses */
          }
        }}
      />
    </div>
  );
}
