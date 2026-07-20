export const metadata = { title: "Affiliate Disclosure — Rajasthan Trip Planner" };

/**
 * Phase 9 §4.6 launch checklist. Problem-statement §9/§13: "monetisation
 * via affiliates... ranking is taste/constraint-driven; monetisation never
 * re-orders picks; disclose affiliate links." As of this phase, no booking
 * link on this site carries an affiliate tag or referral code — this page
 * says that plainly rather than implying a monetisation program that
 * doesn't exist yet, and states the commitment for if/when one is added.
 */
export default function AffiliateDisclosurePage() {
  return (
    <main className="mx-auto min-h-screen max-w-2xl px-4 py-12 text-small text-fg-secondary sm:px-6">
      <h1 className="text-h1 text-fg-primary">Affiliate disclosure</h1>

      <section className="mt-6 flex flex-col gap-4">
        <p>
          Booking, stay, and restaurant links in a generated plan point directly to the operator, official site, or
          listing our knowledge base sourced them from. As of today, none of these links carry an affiliate tag,
          referral code, or commission arrangement — we don&apos;t currently earn anything from a link you click.
        </p>
        <p>
          If that changes in the future, any affiliate or referral link will be clearly labelled as such at the point
          you see it, and this page will be updated to reflect it. What will never change: which hotel, restaurant,
          or experience gets recommended to you is driven entirely by your stated taste and constraints — never by
          which link happens to pay more. Verification status (whether a link was actually checked and is live) is
          also independent of any commercial relationship.
        </p>
      </section>
    </main>
  );
}
