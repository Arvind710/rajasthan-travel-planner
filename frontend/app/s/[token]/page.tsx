import Link from "next/link";
import { getSharedPlan } from "@/lib/api";
import { SharedPlanView } from "@/app/s/[token]/shared-plan-view";

/**
 * Phase 8 §4.2: `GET /shared/{token}` (backend) + this route (frontend).
 * EC-I-03: revoked/expired/never-existed all render the exact same tasteful
 * "no longer available" page — distinguishing them would leak whether a
 * token was ever valid.
 */
export default async function SharedTokenPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const plan = await getSharedPlan(token);

  if (!plan) {
    return (
      <main className="flex min-h-screen flex-col items-center justify-center gap-4 px-4 text-center">
        <h1 className="text-h1 text-fg-primary">This shared link is no longer available</h1>
        <p className="max-w-md text-small text-fg-tertiary">
          It may have been revoked or expired. If you know the person who shared it, ask them for a fresh link.
        </p>
        <Link href="/" className="text-small font-medium text-fg-primary underline underline-offset-4">
          Plan your own trip
        </Link>
      </main>
    );
  }

  return <SharedPlanView plan={plan} />;
}
