"use client";

import * as React from "react";
import { MapPin } from "lucide-react";
import { ArchFrame } from "@/components/ui/arch-frame";
import { Badge } from "@/components/ui/badge";
import { VerificationBadge } from "@/components/product/verification-badge";
import { WhyExpandable } from "@/components/product/why-expandable";
import type { StayRecommendation } from "@/lib/types/plan";
import { cn } from "@/lib/utils";

export interface StayCardProps {
  stay: StayRecommendation;
  imageSrc?: string;
  className?: string;
}

export function StayCard({ stay, imageSrc, className }: StayCardProps) {
  return (
    <article className={cn("flex flex-col gap-4 sm:flex-row", className)}>
      <ArchFrame
        src={imageSrc ?? "/stay-placeholder.svg"}
        alt={stay.primary_stay}
        className="aspect-[4/5] w-full flex-none sm:w-40"
      />
      <div className="flex-1">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <p className="inline-flex items-center gap-1 text-caption text-fg-tertiary">
              <MapPin className="h-3 w-3" aria-hidden="true" />
              {stay.city}
            </p>
            <h3 className="text-h2 text-fg-primary">{stay.primary_stay}</h3>
          </div>
          <VerificationBadge verification={stay.verification} />
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-small text-fg-secondary">
          {stay.nightly_rate && <span className="font-medium text-fg-primary">{stay.nightly_rate}</span>}
          {stay.room_type_advice && <span>{stay.room_type_advice}</span>}
        </div>

        {stay.neighbourhood_note && <p className="mt-2 text-small text-fg-secondary">{stay.neighbourhood_note}</p>}

        <div className="mt-2 flex flex-wrap gap-2">
          {stay.cheaper_alternative && <Badge variant="neutral">Cheaper: {stay.cheaper_alternative}</Badge>}
          {stay.splurge_alternative && <Badge variant="marigold">Splurge: {stay.splurge_alternative}</Badge>}
        </div>

        {stay.runner_up && <p className="mt-3 text-caption text-fg-tertiary">Runner-up: {stay.runner_up}</p>}

        <WhyExpandable meta={stay} id={`stay-${stay.city}-${stay.primary_stay}`} className="mt-2" />
      </div>
    </article>
  );
}
