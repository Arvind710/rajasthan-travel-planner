export const metadata = { title: "Privacy — Rajasthan Trip Planner" };

/**
 * Phase 8 §4.5: a short, human-readable summary of `Docs/privacy.md` (the
 * authoritative policy). Kept intentionally brief — this is a summary
 * page, not a rendering of the full legal document.
 */
export default function PrivacyPage() {
  return (
    <main className="mx-auto min-h-screen max-w-2xl px-4 py-12 text-small text-fg-secondary sm:px-6">
      <h1 className="text-h1 text-fg-primary">Privacy</h1>

      <section className="mt-6 flex flex-col gap-4">
        <p>
          Planning a trip never requires an account. Guest trips are tied to an anonymous id in a signed cookie on your
          device, not to your identity.
        </p>
        <p>
          Sensitive fields you tell us (nationality, travel dates, party composition, and similar) are encrypted at rest
          before being stored. They&apos;re only ever decrypted to build your plan.
        </p>
        <p>
          We don&apos;t train any AI model on your data. Our LLM providers&apos; no-training options are enabled where
          available.
        </p>
        <p>
          You can delete everything tied to your account at any time from the footer of the homepage, or delete a single
          trip from that trip&apos;s page. Deletion cascades immediately and is irreversible.
        </p>
        <p>A shared trip link never exposes who created it — only the plan itself.</p>
      </section>
    </main>
  );
}
