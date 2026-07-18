import Link from "next/link";
import { Button } from "@/components/ui/button";
import { PatternSurface } from "@/components/ui/pattern-surface";

// Phase 6 is the design system, not the screens (that's Phase 7) — this is
// a minimal, on-token holding page, not a signature-experience build.
export default function Home() {
  return (
    <main className="relative flex min-h-screen flex-col items-center justify-center gap-6 overflow-hidden bg-surface-page p-8 text-center">
      <PatternSurface />
      <div className="relative flex w-full min-w-0 flex-col items-center gap-4">
        <p className="text-caption font-semibold uppercase tracking-widest text-indigo-700">Rajasthan Trip Planner</p>
        {/* min-w-0 defeats the flex-item default `min-width: auto`, which
            otherwise refuses to shrink text below its unwrapped line width
            and overflows the viewport on narrow screens (EC-H-05). */}
        <h1 className="text-display w-full max-w-2xl min-w-0 text-fg-primary">
          A multi-agent travel planner, built like a magazine.
        </h1>
        <p className="w-full max-w-md min-w-0 text-body text-fg-secondary">
          The design system is live. Screens land in Phase 7 — for now, see every themed component in the dev gallery.
        </p>
        <Button asChild size="lg">
          <Link href="/dev/gallery">Open the dev gallery</Link>
        </Button>
      </div>
    </main>
  );
}
