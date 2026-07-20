"use client";

import * as React from "react";
import { Sparkles } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { trackProductEvent } from "@/lib/api";
import type { Link as PlanLink } from "@/lib/types/plan";

export interface NodeMetaLike {
  rationale?: string | null;
  links?: PlanLink[];
  kb_ids?: string[];
}

export interface WhyExpandableProps {
  meta: NodeMetaLike;
  /** Unique id scoping this accordion instance (e.g. `activity-${name}`). */
  id: string;
  className?: string;
}

/**
 * The trust engine, one tap away — never buried. Renders NodeMeta.rationale
 * plus any source links, gated behind a marigold "Why?" affordance.
 */
export function WhyExpandable({ meta, id, className }: WhyExpandableProps) {
  if (!meta.rationale && (!meta.links || meta.links.length === 0)) return null;

  return (
    <Accordion type="single" collapsible className={className}>
      <AccordionItem value={id} className="border-none">
        <AccordionTrigger className="inline-flex h-11 w-auto flex-none items-center gap-1 text-caption font-semibold text-marigold-text hover:text-marigold-text [&>svg]:text-marigold-500">
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          Why?
        </AccordionTrigger>
        <AccordionContent>
          {meta.rationale && <p className="text-small text-fg-secondary">{meta.rationale}</p>}
          {meta.links && meta.links.length > 0 && (
            <ul className="mt-2 flex flex-col gap-1">
              {meta.links.map((link) => (
                <li key={link.url}>
                  <a
                    href={link.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={() => trackProductEvent("link_clicked", null, { link_type: "source", label: link.label })}
                    className="text-caption text-fg-link underline underline-offset-2 hover:no-underline"
                  >
                    {link.label}
                  </a>
                </li>
              ))}
            </ul>
          )}
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}
