"use client";

import * as React from "react";

/**
 * True once the referenced element has ever been on or near screen. Used to
 * gate mounting expensive components (a MapLibre map, a whole gallery
 * section) until they're actually worth paying for.
 *
 * Checks real geometry synchronously on mount *in addition to* setting up
 * an IntersectionObserver for later — an observer's first callback is
 * inherently async (fires on a later paint/observation tick), which is fine
 * for "will scroll into view eventually" but leaves a real gap for the
 * common case where the element is already on screen at mount time (a
 * direct #id deep link, a same-URL reload, or simply being high enough on
 * the page): relying on the observer alone left components stuck showing
 * their loading skeleton indefinitely in exactly that case.
 */
export function useInViewport<T extends HTMLElement>(rootMargin = "400px") {
  const ref = React.useRef<T>(null);
  const [inView, setInView] = React.useState(false);

  React.useEffect(() => {
    if (inView || !ref.current) return;

    const rect = ref.current.getBoundingClientRect();
    if (rect.top < window.innerHeight * 3 && rect.bottom > -window.innerHeight) {
      setInView(true);
      return;
    }

    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && setInView(true), { rootMargin });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [inView, rootMargin]);

  return { ref, inView };
}
