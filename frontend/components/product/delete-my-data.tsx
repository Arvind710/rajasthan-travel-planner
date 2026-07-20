"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useAuthSession } from "@/lib/use-auth-session";
import { deleteMe, deleteTrip } from "@/lib/api";

/**
 * Phase 8 §4.5: delete-my-data's two frontend entry points --
 * `DeleteAccountDataButton` (footer, site-wide: needs a signed-in session,
 * cascades every trip the account owns) and `DeleteTripButton` (a single
 * trip page: works for a guest too, since `trip_id` is itself the deletion
 * capability there, same as everywhere else in this app).
 */

export function DeleteAccountDataButton({ className }: { className?: string }) {
  const { session, isAuthConfigured } = useAuthSession();
  const [busy, setBusy] = React.useState(false);
  const [done, setDone] = React.useState(false);

  if (!isAuthConfigured) {
    return <span className={className}>Delete my data (sign in first to manage saved trips)</span>;
  }
  if (!session) {
    return <span className={className}>Sign in to delete your saved data</span>;
  }
  if (done) {
    return <span className={className}>All your saved trips have been deleted.</span>;
  }

  const handleClick = async () => {
    if (busy) return;
    if (!window.confirm("Delete every trip saved to your account? This can't be undone.")) return;
    setBusy(true);
    try {
      await deleteMe(session.accessToken);
      setDone(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <button type="button" onClick={handleClick} disabled={busy} className={className}>
      {busy ? "Deleting…" : "Delete my data"}
    </button>
  );
}

export function DeleteTripButton({ tripId, className }: { tripId: string; className?: string }) {
  const router = useRouter();
  const [busy, setBusy] = React.useState(false);

  const handleClick = async () => {
    if (busy) return;
    if (!window.confirm("Delete this trip? This can't be undone.")) return;
    setBusy(true);
    try {
      await deleteTrip(tripId);
      router.push("/");
    } finally {
      setBusy(false);
    }
  };

  return (
    <button type="button" onClick={handleClick} disabled={busy} className={className}>
      {busy ? "Deleting…" : "Delete this trip"}
    </button>
  );
}
