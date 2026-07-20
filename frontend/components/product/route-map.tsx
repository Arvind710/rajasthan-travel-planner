"use client";

import * as React from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { lookupCityCoords } from "@/lib/rajasthan-cities";
import { usePrefersReducedMotion } from "@/lib/use-reduced-motion";
import { cn } from "@/lib/utils";

// Free, no-API-key vector basemap (OpenFreeMap / OSM Liberty style) — no
// paid vendor, per architecture.md §5.1.
const MAP_STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";
const TILE_LOAD_TIMEOUT_MS = 3000;

export interface RouteMapDay {
  day_number: number;
  city_id?: string | null;
}

export interface RouteMapProps {
  citySequence: string[];
  days?: RouteMapDay[];
  className?: string;
  /** Controlled active-day filter (e.g. driven by the plan document's scroll-spy). Falls back to internal state when omitted — fully backward-compatible with Phase 6 gallery usage. */
  activeDay?: "all" | number;
  onActiveDayChange?: (day: "all" | number) => void;
  /** Fired when a numbered city pin is tapped — the plan document uses this to scroll to that city's day (phase-7 §4.4 "tapping a pin scrolls to the activity"). */
  onCityClick?: (cityName: string) => void;
}

function arcPoints(a: [number, number], b: [number, number], segments = 24): [number, number][] {
  const mid: [number, number] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len = Math.hypot(dx, dy) || 1;
  // Perpendicular offset, lifted "north" a little to read as an arc, not a straight line.
  const lift = len * 0.12;
  const control: [number, number] = [mid[0] - (dy / len) * lift, mid[1] + (dx / len) * lift];

  const points: [number, number][] = [];
  for (let i = 0; i <= segments; i++) {
    const t = i / segments;
    const x = (1 - t) * (1 - t) * a[0] + 2 * (1 - t) * t * control[0] + t * t * b[0];
    const y = (1 - t) * (1 - t) * a[1] + 2 * (1 - t) * t * control[1] + t * t * b[1];
    points.push([x, y]);
  }
  return points;
}

/** Numbered city pins, arc polylines between consecutive stops, and a day-layer toggle. */
export function RouteMap({ citySequence, days = [], className, activeDay: activeDayProp, onActiveDayChange, onCityClick }: RouteMapProps) {
  const containerRef = React.useRef<HTMLDivElement>(null);
  const mapRef = React.useRef<maplibregl.Map | null>(null);
  const [status, setStatus] = React.useState<"loading" | "ready" | "fallback">("loading");
  const [internalActiveDay, setInternalActiveDay] = React.useState<"all" | number>("all");
  const activeDay = activeDayProp ?? internalActiveDay;
  const setActiveDay = React.useCallback(
    (day: "all" | number) => {
      if (activeDayProp === undefined) setInternalActiveDay(day);
      onActiveDayChange?.(day);
    },
    [activeDayProp, onActiveDayChange],
  );
  const onCityClickRef = React.useRef(onCityClick);
  React.useEffect(() => {
    onCityClickRef.current = onCityClick;
  }, [onCityClick]);
  const reducedMotion = usePrefersReducedMotion();

  const cities = React.useMemo(
    () =>
      citySequence
        .map((name, i) => ({ name, order: i + 1, coords: lookupCityCoords(name) }))
        .filter((c): c is { name: string; order: number; coords: [number, number] } => c.coords !== null),
    [citySequence],
  );

  const dayCityIds = React.useMemo(() => {
    if (activeDay === "all") return null;
    const match = days.find((d) => d.day_number === activeDay);
    return match?.city_id ? new Set([match.city_id.toLowerCase()]) : new Set<string>();
  }, [activeDay, days]);

  React.useEffect(() => {
    if (!containerRef.current || cities.length === 0) {
      setStatus("fallback");
      return;
    }

    let cancelled = false;
    const fallbackTimer = window.setTimeout(() => {
      if (!cancelled) setStatus((s) => (s === "loading" ? "fallback" : s));
    }, TILE_LOAD_TIMEOUT_MS);

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: MAP_STYLE_URL,
      center: cities[0].coords,
      zoom: 5.5,
      attributionControl: { compact: true },
      cooperativeGestures: true,
    });
    mapRef.current = map;

    const onReady = () => {
      if (cancelled) return;
      window.clearTimeout(fallbackTimer);
      setStatus("ready");

      const bounds = new maplibregl.LngLatBounds();
      cities.forEach((c) => bounds.extend(c.coords));
      map.fitBounds(bounds, { padding: 48, duration: reducedMotion ? 0 : 800 });

      cities.forEach((c) => {
        const el = document.createElement("div");
        el.className = "route-map-pin";
        el.setAttribute("role", "button");
        el.setAttribute("tabindex", "0");
        el.style.cursor = "pointer";
        el.setAttribute("aria-label", `Stop ${c.order}: ${c.name} — jump to this day`);
        el.textContent = String(c.order);
        const activate = () => onCityClickRef.current?.(c.name);
        el.addEventListener("click", activate);
        el.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            activate();
          }
        });
        new maplibregl.Marker({ element: el }).setLngLat(c.coords).addTo(map);
      });

      for (let i = 0; i < cities.length - 1; i++) {
        const from = cities[i];
        const to = cities[i + 1];
        const id = `arc-${i}`;
        const dimmed =
          dayCityIds !== null &&
          !(dayCityIds.has(from.name.toLowerCase()) || dayCityIds.has(to.name.toLowerCase()));
        map.addSource(id, {
          type: "geojson",
          data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: arcPoints(from.coords, to.coords) } },
        });
        map.addLayer({
          id,
          type: "line",
          source: id,
          paint: {
            "line-color": "#27406B",
            "line-width": 3,
            "line-opacity": dimmed ? 0.15 : 0.85,
            "line-dasharray": [0.1, 1.6],
          },
          layout: { "line-cap": "round", "line-join": "round" },
        });
      }
    };

    map.on("load", onReady);
    map.on("error", () => {
      if (!cancelled) {
        window.clearTimeout(fallbackTimer);
        setStatus("fallback");
      }
    });

    return () => {
      cancelled = true;
      window.clearTimeout(fallbackTimer);
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cities, activeDay]);

  const dayOptions = Array.from(new Set(days.map((d) => d.day_number))).sort((a, b) => a - b);

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {dayOptions.length > 0 && status === "ready" && (
        <ToggleGroup
          type="single"
          value={activeDay === "all" ? "all" : String(activeDay)}
          onValueChange={(v) => v && setActiveDay(v === "all" ? "all" : Number(v))}
          aria-label="Filter route by day"
        >
          <ToggleGroupItem value="all">All days</ToggleGroupItem>
          {dayOptions.map((d) => (
            <ToggleGroupItem key={d} value={String(d)}>
              Day {d}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}

      <div className="relative aspect-[4/3] w-full overflow-hidden rounded-[var(--radius-card)] border border-border-subtle bg-surface-sunken sm:aspect-video">
        <div ref={containerRef} className={cn("h-full w-full", status !== "ready" && "invisible")} />

        {status === "loading" && (
          <div className="absolute inset-0 flex items-center justify-center" role="status" aria-live="polite">
            <span className="text-small text-fg-tertiary">Loading map…</span>
          </div>
        )}

        {status === "fallback" && (
          <ol className="absolute inset-0 flex flex-col justify-center gap-3 overflow-y-auto p-6" aria-label="Route, list view">
            {citySequence.map((name, i) => (
              <li key={`${name}-${i}`} className="flex items-center gap-3">
                <span className="flex h-7 w-7 flex-none items-center justify-center rounded-full bg-indigo-700 text-caption font-semibold text-fg-inverse">
                  {i + 1}
                </span>
                <span className="text-small font-medium text-fg-primary">{name}</span>
                {i < citySequence.length - 1 && <span className="text-fg-tertiary" aria-hidden="true">→</span>}
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}
