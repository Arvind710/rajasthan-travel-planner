"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { VisuallyHidden } from "@radix-ui/react-visually-hidden";
import { X, MessageCircle } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { SchemaField } from "@/components/product/schema-field";
import { AdvisoryBanner } from "@/components/product/advisory-banner";
import { fetchTravellerProfileSchema, parseProfileSchema, buildProfilePatch, readSlotAt, type SchemaGroup } from "@/lib/schema-form";
import { useProfileDraftStore } from "@/lib/profile-draft-store";
import { mergeProfile } from "@/lib/trip-actions";
import { cn } from "@/lib/utils";

export interface DetailPanelProps {
  tripId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** True once PROFILE_FREEZE has happened — edits must route to revision chat instead of merging (EC-B-07/08, EV-P7-08). */
  frozen: boolean;
  onRouteToRevision: () => void;
  /** The merged "what we know" profile (session-explicit overlay + optional fixture-mode base) — see `lib/profile-draft-store.ts`'s `draftToProfileShape`. Drives both value and provenance display via `readSlotAt`. */
  profile: Record<string, unknown> | null;
}

/**
 * "Add more detail" — the schema-generated structured panel (phase-7 §4.6,
 * problem-statement §6.3). Available from intake through PROFILE_FREEZE;
 * never blocks the chat path (it's a slide-over, not a required step).
 * Fields are entirely driven by `lib/schema-form.ts`'s generic walker over
 * `GET /meta/schema` — a backend field addition needs zero changes here.
 */
export function DetailPanel({ tripId, open, onOpenChange, frozen, onRouteToRevision, profile }: DetailPanelProps) {
  const [groups, setGroups] = React.useState<SchemaGroup[] | null>(null);
  const [loadError, setLoadError] = React.useState(false);
  const setField = useProfileDraftStore((s) => s.setField);

  React.useEffect(() => {
    if (!open || groups || loadError) return;
    fetchTravellerProfileSchema()
      .then((schema) => setGroups(parseProfileSchema(schema)))
      .catch(() => setLoadError(true));
  }, [open, groups, loadError]);

  const handleChange = async (path: string, value: unknown) => {
    setField(path, value);
    if (!frozen) {
      try {
        await mergeProfile(tripId, buildProfilePatch(path, value));
      } catch {
        // Best-effort merge — the local draft (source of truth for this
        // session's provenance display) already has the value; a failed
        // PUT here just means the next chat turn re-establishes it.
      }
    }
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-ink-900/40 backdrop-blur-[1px] transition-opacity duration-[var(--duration-base)] ease-[var(--ease-out-soft)] data-[state=closed]:opacity-0 data-[state=open]:opacity-100 motion-reduce:transition-none" />
        <DialogPrimitive.Content
          className={cn(
            "fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col gap-0 border-l border-border-subtle bg-surface-page shadow-[var(--shadow-soft-2)]",
            "transition-transform duration-[var(--duration-base)] ease-[var(--ease-out-soft)] motion-reduce:transition-none",
            "data-[state=closed]:translate-x-full data-[state=open]:translate-x-0",
          )}
        >
          <VisuallyHidden>
            <DialogPrimitive.Title>Add more detail</DialogPrimitive.Title>
            <DialogPrimitive.Description>An optional, schema-generated form covering every trip-planning variable.</DialogPrimitive.Description>
          </VisuallyHidden>

          <div className="flex items-center justify-between border-b border-border-subtle p-4">
            <div>
              <p className="text-h2 text-fg-primary">Add more detail</p>
              <p className="text-caption text-fg-tertiary">Optional — merges straight into your profile.</p>
            </div>
            <DialogPrimitive.Close className="rounded-[var(--radius-control)] p-2 text-fg-tertiary hover:bg-surface-sunken hover:text-fg-primary">
              <X className="h-4 w-4" aria-hidden="true" />
              <span className="sr-only">Close</span>
            </DialogPrimitive.Close>
          </div>

          <div className="flex-1 overflow-y-auto p-4">
            {frozen && (
              <AdvisoryBanner tone="neutral" icon="info" title="Trip details are locked in" className="mb-4">
                Changes here won&apos;t apply anymore — describe what you&apos;d like changed in the revision chat instead.
                <button
                  type="button"
                  onClick={() => {
                    onOpenChange(false);
                    onRouteToRevision();
                  }}
                  className="mt-2 inline-flex items-center gap-1.5 text-caption font-semibold text-fg-link underline underline-offset-2"
                >
                  <MessageCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  Go to revision chat
                </button>
              </AdvisoryBanner>
            )}

            {loadError && (
              <AdvisoryBanner tone="danger" icon="warning" title="Couldn't load the detail form">
                Try reopening this panel in a moment.
              </AdvisoryBanner>
            )}

            {!groups && !loadError && <p className="text-small text-fg-tertiary">Loading…</p>}

            {groups && (
              <Accordion type="multiple" defaultValue={groups.slice(0, 1).map((g) => g.key)}>
                {groups.map((group) => (
                  <AccordionItem key={group.key} value={group.key}>
                    <AccordionTrigger>{group.title}</AccordionTrigger>
                    <AccordionContent>
                      <div className="flex flex-col gap-5 py-1">
                        {group.fields.map((field) => {
                          const slot = readSlotAt(profile, field.path);
                          return (
                            <SchemaField
                              key={field.path}
                              field={field}
                              value={slot.value}
                              provenance={slot.status}
                              disabled={frozen}
                              onChange={(value) => handleChange(field.path, value)}
                            />
                          );
                        })}
                      </div>
                    </AccordionContent>
                  </AccordionItem>
                ))}
              </Accordion>
            )}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
