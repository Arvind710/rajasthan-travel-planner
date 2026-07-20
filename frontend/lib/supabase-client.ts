import { createClient, type SupabaseClient } from "@supabase/supabase-js";

/**
 * Phase 8 §4.3: Supabase Auth (Google + email magic link) — client-side
 * only, this app never talks to Supabase from the backend except to verify
 * the JWT it issues (backend/app/auth.py). Deliberately `null` when the env
 * vars aren't configured (no real Supabase project in this dev/eval
 * environment) rather than throwing — every caller checks `isAuthConfigured`
 * first, so "no account features available" degrades gracefully instead of
 * crashing the whole app. Guest planning never depends on this.
 */

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

export const isAuthConfigured = Boolean(url && anonKey);

let client: SupabaseClient | null = null;
if (isAuthConfigured) {
  client = createClient(url as string, anonKey as string);
}

export const supabase = client;
