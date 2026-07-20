"use client";

import * as React from "react";
import {
  Heart,
  Castle,
  Sunset,
  Landmark,
  Scissors,
  PawPrint,
  PartyPopper,
  Compass,
  ListChecks,
  UtensilsCrossed,
  Flower2,
  Leaf,
  Building2,
  Camera,
  Moon,
  HeartPulse,
  Wheat,
  Sparkle,
  Download,
  Share2,
  RotateCcw,
} from "lucide-react";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { VisuallyHidden } from "@radix-ui/react-visually-hidden";
import { Button } from "@/components/ui/button";
import {
  computeArchetype,
  tasteInputsFromProfile,
  topInterests,
  mostDistinctiveDials,
  glyphForInterest,
  interestLabel,
} from "@/lib/archetypes";
import type { TravellerProfile } from "@/lib/types/traveller";
import { cn } from "@/lib/utils";

const GLYPHS: Record<string, React.ComponentType<{ className?: string }>> = {
  Heart,
  Castle,
  Sunset,
  Landmark,
  Scissors,
  PawPrint,
  PartyPopper,
  Compass,
  ListChecks,
  UtensilsCrossed,
  Flower2,
  Leaf,
  Building2,
  Camera,
  Moon,
  HeartPulse,
  Wheat,
};

function Glyph({ name, className }: { name: string; className?: string }) {
  const Icon = GLYPHS[name] ?? Sparkle;
  return <Icon className={className} aria-hidden="true" />;
}

export interface PersonalityCardProps {
  profile: TravellerProfile | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

type ExportState = "idle" | "exporting" | "done" | "error";

/**
 * The Trip Personality Card (phase-7 §4.5, problem-statement §10) — a
 * delight interstitial shown while generation runs (and reopenable from the
 * plan header afterward). Archetype is computed deterministically from the
 * taste vector (`lib/archetypes.ts`), never an LLM call. PNG export never
 * shows a silent blank on failure (EV-P7-03) — a failed capture surfaces an
 * explicit retry affordance.
 */
export function PersonalityCard({ profile, open, onOpenChange }: PersonalityCardProps) {
  const cardRef = React.useRef<HTMLDivElement>(null);
  const [exportState, setExportState] = React.useState<ExportState>("idle");
  // Lazy-initialized (not effect-derived): this Dialog's content never
  // renders during SSR (Radix only mounts DialogContent once `open` is
  // true, which only happens client-side after a user/event triggers it),
  // so reading `navigator` directly here carries no hydration-mismatch risk
  // and needs no post-mount effect.
  const [canShareFiles] = React.useState(
    () => typeof navigator !== "undefined" && typeof navigator.share === "function" && typeof navigator.canShare === "function",
  );

  const archetype = React.useMemo(() => computeArchetype(profile), [profile]);
  const taste = React.useMemo(() => tasteInputsFromProfile(profile), [profile]);
  const topThree = React.useMemo(() => topInterests(taste.interestWeights, 3), [taste.interestWeights]);
  const dials = React.useMemo(() => mostDistinctiveDials(taste, 2), [taste]);

  async function captureBlob(): Promise<Blob | null> {
    if (!cardRef.current) return null;
    const { toBlob } = await import("html-to-image");
    return toBlob(cardRef.current, { pixelRatio: 2 });
  }

  async function handleSaveImage() {
    setExportState("exporting");
    try {
      const blob = await captureBlob();
      if (!blob) throw new Error("capture produced no image");
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `rajasthan-trip-personality-${archetype.id}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setExportState("done");
    } catch {
      setExportState("error");
    }
  }

  async function handleShare() {
    setExportState("exporting");
    try {
      const blob = await captureBlob();
      if (!blob) throw new Error("capture produced no image");
      const file = new File([blob], `rajasthan-trip-personality-${archetype.id}.png`, { type: "image/png" });
      if (navigator.canShare?.({ files: [file] })) {
        await navigator.share({ files: [file], title: archetype.name, text: `I'm a ${archetype.name} — ${archetype.tagline}` });
        setExportState("done");
      } else {
        await handleSaveImage();
      }
    } catch {
      setExportState("error");
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <VisuallyHidden>
          <DialogTitle>Your Trip Personality Card</DialogTitle>
        </VisuallyHidden>

        <div
          ref={cardRef}
          className="flex flex-col gap-5 rounded-[var(--radius-hero)] bg-[linear-gradient(155deg,#27406b_0%,#33548f_55%,#7a2e2e_100%)] p-6 text-fg-inverse"
        >
          <p className="text-caption font-semibold uppercase tracking-widest text-fg-inverse/80">Your trip personality</p>
          <div>
            <h2 className="text-h1 text-fg-inverse">{archetype.name}</h2>
            <p className="mt-1 text-small text-fg-inverse/85">{archetype.tagline}</p>
          </div>

          {topThree.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {topThree.map((tag) => (
                <span key={tag} className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1.5 text-caption font-medium">
                  <Glyph name={glyphForInterest(tag)} className="h-3.5 w-3.5" />
                  {interestLabel(tag)}
                </span>
              ))}
            </div>
          )}

          <div className="flex flex-col gap-3">
            {dials.map((dial) => (
              <div key={dial.key}>
                <div className="flex items-center justify-between text-caption text-fg-inverse/80">
                  <span>{dial.poleZeroLabel}</span>
                  <span>{dial.poleTenLabel}</span>
                </div>
                <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-white/15" role="img" aria-label={`${dial.label}: ${dial.value} of 10`}>
                  <div className="h-full rounded-full bg-marigold-500" style={{ width: `${dial.value * 10}%` }} />
                </div>
              </div>
            ))}
          </div>

          <p className="text-caption text-fg-inverse/60">Rajasthan Trip Planner</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" onClick={handleSaveImage} disabled={exportState === "exporting"}>
            <Download className="h-4 w-4" aria-hidden="true" />
            Save image
          </Button>
          {canShareFiles && (
            <Button size="sm" variant="secondary" onClick={handleShare} disabled={exportState === "exporting"}>
              <Share2 className="h-4 w-4" aria-hidden="true" />
              Share
            </Button>
          )}
          {exportState === "error" && (
            <span role="alert" className={cn("inline-flex items-center gap-1.5 text-caption font-medium text-fg-danger")}>
              Couldn&apos;t create the image.
              <button type="button" onClick={handleSaveImage} className="inline-flex items-center gap-1 underline underline-offset-2">
                <RotateCcw className="h-3 w-3" aria-hidden="true" />
                Retry
              </button>
            </span>
          )}
          {exportState === "done" && <span className="text-caption text-status-verified">Saved.</span>}
        </div>
      </DialogContent>
    </Dialog>
  );
}
