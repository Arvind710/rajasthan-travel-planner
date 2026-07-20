import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  images: {
    // The only SVG served through next/image is our own self-hosted,
    // self-authored landing artwork (public/landing-hero.svg) — never a
    // user- or KB-sourced URL — so the documented-safe combination (strict
    // CSP + forced download disposition) is appropriate here.
    dangerouslyAllowSVG: true,
    contentDispositionType: "attachment",
    contentSecurityPolicy: "default-src 'self'; script-src 'none'; sandbox;",
  },
};

export default nextConfig;
