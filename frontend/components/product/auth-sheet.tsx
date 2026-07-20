"use client";

import * as React from "react";
import { Mail } from "lucide-react";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { supabase, isAuthConfigured } from "@/lib/supabase-client";

export interface AuthSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/**
 * Phase 8 §4.3: "minimal, on-brand auth sheet — not a separate page."
 * Google social login + email magic link, both handled entirely by
 * Supabase Auth client-side; this component never sees a password.
 * Planning itself never routes through here — this only ever opens from a
 * deliberate "Save this plan" action.
 */
export function AuthSheet({ open, onOpenChange }: AuthSheetProps) {
  const [email, setEmail] = React.useState("");
  const [sent, setSent] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);

  const handleGoogle = async () => {
    if (!supabase) return;
    setError(null);
    const { error: signInError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: typeof window !== "undefined" ? window.location.href : undefined },
    });
    if (signInError) setError(signInError.message);
  };

  const handleMagicLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supabase || !email.trim()) return;
    setSubmitting(true);
    setError(null);
    const { error: otpError } = await supabase.auth.signInWithOtp({
      email: email.trim(),
      options: { emailRedirectTo: typeof window !== "undefined" ? window.location.href : undefined },
    });
    setSubmitting(false);
    if (otpError) {
      setError(otpError.message);
      return;
    }
    setSent(true);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-sm">
        <DialogTitle>Save this plan</DialogTitle>
        {!isAuthConfigured ? (
          <p className="text-small text-fg-tertiary">
            Account sign-in isn&apos;t configured on this deployment yet — your plan is still safe to keep planning as a
            guest.
          </p>
        ) : sent ? (
          <p className="text-small text-fg-secondary">
            Check <strong>{email}</strong> for a sign-in link. Come back to this tab once you&apos;ve clicked it.
          </p>
        ) : (
          <div className="flex flex-col gap-4">
            <p className="text-small text-fg-tertiary">
              Sign in to keep this trip across devices. Planning never requires an account — this only saves it.
            </p>
            <Button variant="secondary" onClick={handleGoogle} className="justify-center">
              Continue with Google
            </Button>
            <div className="flex items-center gap-3 text-caption text-fg-tertiary">
              <div className="h-px flex-1 bg-border-subtle" />
              or
              <div className="h-px flex-1 bg-border-subtle" />
            </div>
            <form onSubmit={handleMagicLink} className="flex flex-col gap-2">
              <Input
                type="email"
                required
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-label="Email address"
              />
              <Button type="submit" disabled={submitting} className="justify-center">
                <Mail className="h-4 w-4" aria-hidden="true" />
                Email me a sign-in link
              </Button>
            </form>
            {error && <p className="text-caption text-status-dead">{error}</p>}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
