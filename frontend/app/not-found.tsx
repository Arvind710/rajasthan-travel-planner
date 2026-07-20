import Link from "next/link";
import { Button } from "@/components/ui/button";

export const metadata = { title: "Page not found — Rajasthan Trip Planner" };

/**
 * Phase 9 §4.6 launch checklist: an on-brand 404, not the framework default.
 */
export default function NotFound() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 px-4 text-center">
      <p className="text-caption font-medium uppercase tracking-wide text-marigold-text">404</p>
      <h1 className="text-h1 text-fg-primary">This page wandered off the map</h1>
      <p className="max-w-md text-small text-fg-tertiary">
        Whatever you were looking for isn&apos;t here. It may have moved, or the link might be off.
      </p>
      <Button asChild size="sm">
        <Link href="/">Plan a trip instead</Link>
      </Button>
    </main>
  );
}
