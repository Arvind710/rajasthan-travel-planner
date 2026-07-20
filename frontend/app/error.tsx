"use client";

import { useEffect } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";

/**
 * Phase 9 §4.6 launch checklist: an on-brand 500/error boundary, not the
 * framework default. Next.js requires this to be a Client Component.
 */
export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 px-4 text-center">
      <p className="text-caption font-medium uppercase tracking-wide text-marigold-text">Something went wrong</p>
      <h1 className="text-h1 text-fg-primary">We hit a snag on our end</h1>
      <p className="max-w-md text-small text-fg-tertiary">
        This wasn&apos;t your fault. Try again, or head back and start fresh — nothing you&apos;ve already saved is
        affected.
      </p>
      <div className="flex gap-3">
        <Button size="sm" onClick={reset}>
          Try again
        </Button>
        <Button asChild size="sm" variant="secondary">
          <Link href="/">Back to start</Link>
        </Button>
      </div>
    </main>
  );
}
