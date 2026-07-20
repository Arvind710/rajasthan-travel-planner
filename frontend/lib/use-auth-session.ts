"use client";

import * as React from "react";
import { supabase, isAuthConfigured } from "@/lib/supabase-client";
import { adoptGuestTrips } from "@/lib/api";

export interface AuthSession {
  userId: string;
  accessToken: string;
  email: string | null;
}

/**
 * Phase 8 §4.3: the one place that watches Supabase's auth state and, the
 * instant a session appears (fresh login OR an already-persisted session
 * from a previous visit), fires the guest-trip adoption call exactly once
 * per session. "Auth never gates planning" holds here too — this hook is
 * inert (returns `null`/no-ops) whenever Supabase isn't configured.
 */
export function useAuthSession() {
  const [session, setSession] = React.useState<AuthSession | null>(null);
  const adoptedForRef = React.useRef<string | null>(null);

  React.useEffect(() => {
    if (!supabase) return;

    const applySession = (next: AuthSession | null) => {
      setSession(next);
      if (next && adoptedForRef.current !== next.userId) {
        adoptedForRef.current = next.userId;
        adoptGuestTrips(next.accessToken).catch(() => {
          // Adoption is a best-effort convenience (claim pre-login guest
          // trips) -- a transient failure here must never block the user
          // from using their now-logged-in session.
        });
      }
    };

    supabase.auth.getSession().then(({ data }) => {
      const s = data.session;
      applySession(s ? { userId: s.user.id, accessToken: s.access_token, email: s.user.email ?? null } : null);
    });

    const { data: subscription } = supabase.auth.onAuthStateChange((_event, s) => {
      applySession(s ? { userId: s.user.id, accessToken: s.access_token, email: s.user.email ?? null } : null);
    });

    return () => subscription.subscription.unsubscribe();
  }, []);

  const signOut = React.useCallback(async () => {
    await supabase?.auth.signOut();
    setSession(null);
  }, []);

  return { session, isAuthConfigured, signOut };
}
