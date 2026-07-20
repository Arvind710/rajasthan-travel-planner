"use client";

import * as React from "react";
import { Download, CalendarDays, MapPin, Share2, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { planPdfUrl, planIcsUrl, shareTrip, getMapsLinks } from "@/lib/api";

export interface ExportMenuProps {
  tripId: string;
  /** Rendered inert (same DOM shape, no interaction) before the plan is
   * done — always mounted rather than conditionally rendered, so its
   * appearance never itself causes a layout shift during generation
   * (EV-P7-02's CLS budget covers exactly this window). */
  disabled?: boolean;
}

/**
 * Phase 8 §4.1/§4.2: PDF/ics downloads are plain links (the backend streams
 * the file with the right content-type/disposition — no client-side
 * blob-juggling needed); "Share" mints a token and copies the link, the
 * simplest UI that satisfies "shareable read-only link" without a second
 * dialog to build and maintain.
 */
export function ExportMenu({ tripId, disabled = false }: ExportMenuProps) {
  const [copied, setCopied] = React.useState(false);
  const [sharing, setSharing] = React.useState(false);
  const [mapsLoading, setMapsLoading] = React.useState(false);

  const handleMaps = async () => {
    if (mapsLoading) return;
    setMapsLoading(true);
    try {
      const { links } = await getMapsLinks(tripId);
      // One tab per day is a real (if blunt) way to hand over every day's
      // pins without building a day-picker UI just for this menu; capped so
      // a long trip doesn't spawn dozens of popups (most browsers block
      // more than a handful fired synchronously anyway).
      for (const link of links.slice(0, 5)) {
        window.open(link.maps_url, "_blank", "noopener,noreferrer");
      }
    } catch {
      // Best-effort convenience action.
    } finally {
      setMapsLoading(false);
    }
  };

  const handleShare = async () => {
    if (sharing) return;
    setSharing(true);
    try {
      const { shareUrl } = await shareTrip(tripId);
      await navigator.clipboard.writeText(shareUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch {
      // Sharing is a convenience action -- a failure here shouldn't
      // interrupt anything else on the page.
    } finally {
      setSharing(false);
    }
  };

  const linkClassName = cn(disabled && "pointer-events-none opacity-50");

  return (
    <div className="flex items-center gap-1.5">
      <Button variant="ghost" size="sm" asChild>
        <a href={planPdfUrl(tripId)} download tabIndex={disabled ? -1 : 0} aria-disabled={disabled} className={linkClassName}>
          <Download className="h-4 w-4" aria-hidden="true" />
          PDF
        </a>
      </Button>
      <Button variant="ghost" size="sm" asChild>
        <a href={planIcsUrl(tripId)} download tabIndex={disabled ? -1 : 0} aria-disabled={disabled} className={linkClassName}>
          <CalendarDays className="h-4 w-4" aria-hidden="true" />
          Calendar
        </a>
      </Button>
      <Button variant="ghost" size="sm" onClick={handleMaps} disabled={disabled || mapsLoading}>
        <MapPin className="h-4 w-4" aria-hidden="true" />
        Maps
      </Button>
      <Button variant="ghost" size="sm" onClick={handleShare} disabled={disabled || sharing}>
        {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Share2 className="h-4 w-4" aria-hidden="true" />}
        {copied ? "Link copied" : "Share"}
      </Button>
    </div>
  );
}
