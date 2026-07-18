import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

/**
 * Every custom color name registered in the `@theme` block of
 * design/tokens.css. tailwind-merge ships a fixed list of Tailwind's
 * *default* color names (red-500, zinc-900, ...) and has no way to discover
 * a project's custom theme automatically — without this, it can't tell that
 * e.g. `text-fg-inverse` is a color utility, falls back to lumping it into
 * the same conflict group as unrelated `text-{size}` classes like
 * `text-small`, and silently drops whichever one appears earlier in a
 * className string. That exact bug shipped once already (Button's "primary"
 * variant rendered with inherited ink-900 text instead of white — caught by
 * the Lighthouse accessibility contrast audit, not by eye).
 */
const CUSTOM_COLOR_NAMES = [
  "sand-50",
  "sand-100",
  "sand-200",
  "ink-900",
  "ink-700",
  "ink-500",
  "indigo-700",
  "indigo-600",
  "indigo-100",
  "marigold-500",
  "marigold-600",
  "marigold-text",
  "maroon-700",
  "verified",
  "flag",
  "danger",
  "white",
  "surface-page",
  "surface-raised",
  "surface-sunken",
  "surface-accent",
  "surface-indigo",
  "surface-indigo-soft",
  "surface-marigold",
  "fg-primary",
  "fg-secondary",
  "fg-tertiary",
  "fg-inverse",
  "fg-link",
  "fg-on-indigo",
  "fg-on-marigold",
  "fg-danger",
  "border-subtle",
  "border-default",
  "border-indigo",
  "border-focus",
  "status-verified",
  "status-flag",
  "status-dead",
  "status-unverified",
];

/** The custom type-scale utilities hand-rolled in app/globals.css (`.text-h1` etc, not Tailwind's default `text-sm`/`text-lg` scale). */
const CUSTOM_FONT_SIZE_NAMES = ["display", "h1", "h2", "h3", "small", "caption"];

const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      color: CUSTOM_COLOR_NAMES,
    },
    classGroups: {
      "font-size": [{ text: CUSTOM_FONT_SIZE_NAMES }],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
