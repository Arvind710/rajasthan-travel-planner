"use client";

import * as React from "react";
import { notFound } from "next/navigation";
import { Star, MapPin } from "lucide-react";

import { GallerySection, StateBlock, MobileFrame, LazyMount } from "./gallery-section";

import { ArchFrame } from "@/components/ui/arch-frame";
import { PatternSurface } from "@/components/ui/pattern-surface";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { Slider } from "@/components/ui/slider";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

import { QuickTapChip, QuickTapChipGroup } from "@/components/product/quick-tap-chip";
import { QuestionCard } from "@/components/product/question-card";
import { WhyExpandable } from "@/components/product/why-expandable";
import { VerificationBadge } from "@/components/product/verification-badge";
import { AgentChip } from "@/components/product/agent-chip";
import { DayCard } from "@/components/product/day-card";
import { StayCard } from "@/components/product/stay-card";
import { LedgerTable } from "@/components/product/ledger-table";
import { ChecklistItem } from "@/components/product/checklist-item";
import { TasteDialSlider } from "@/components/product/taste-dial-slider";
import { SectionSkeleton } from "@/components/product/section-skeleton";
import { RouteMapLazy } from "@/components/product/route-map-lazy";
import { PromptComposer, PersonaChipRow } from "@/components/product/prompt-composer";
import { AdvisoryBanner } from "@/components/product/advisory-banner";
import { AnsweredSummaryRow } from "@/components/product/answered-summary-row";
import { DayNav } from "@/components/product/day-nav";
import { PlanHero } from "@/components/product/plan-hero";
import { WhyThisPlan } from "@/components/product/why-this-plan";
import { PersonalityCard } from "@/components/product/personality-card";
import { SchemaField } from "@/components/product/schema-field";
import { RevisionComposer } from "@/components/product/revision-composer";

import { GOLDEN_TRIP } from "@/lib/fixtures/golden-trip";
import { GOLDEN_PROFILE } from "@/lib/fixtures/golden-profile";
import { ADVERSARIAL_STAY, ADVERSARIAL_ACTIVITY } from "@/lib/fixtures/adversarial";

const NAV_SECTIONS = [
  "arch-frame",
  "pattern-surface",
  "button",
  "card",
  "input",
  "accordion",
  "dialog",
  "tabs",
  "tooltip",
  "skeleton",
  "badge",
  "slider",
  "toggle-group",
  "quick-tap-chip",
  "question-card",
  "why-expandable",
  "verification-badge",
  "agent-chip",
  "day-card",
  "stay-card",
  "ledger-table",
  "checklist-item",
  "taste-dial-slider",
  "section-skeleton",
  "route-map",
  "prompt-composer",
  "advisory-banner",
  "answered-summary-row",
  "day-nav",
  "plan-hero",
  "why-this-plan",
  "personality-card",
  "schema-field",
  "revision-composer",
];

function GalleryNav() {
  return (
    <nav aria-label="Component sections" className="sticky top-0 z-10 -mx-4 mb-4 overflow-x-auto border-b border-border-subtle bg-surface-page/95 px-4 py-3 backdrop-blur">
      <ul className="flex gap-4 whitespace-nowrap text-caption">
        {NAV_SECTIONS.map((id) => (
          <li key={id} className="shrink-0">
            <a href={`#${id}`} className="text-fg-secondary hover:text-fg-link focus-visible:outline-none">
              {id}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function ButtonGallery() {
  return (
    <GallerySection id="button" title="Button" description="Themed shadcn-style primitive — cva variants over the token layer.">
      <StateBlock label="All variants">
        <div className="flex flex-wrap gap-3">
          <Button variant="primary">Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="accent">Accent</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="destructive">Destructive</Button>
          <Button variant="link">Link style</Button>
        </div>
      </StateBlock>
      <StateBlock label="Sizes">
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm">Small</Button>
          <Button size="md">Medium</Button>
          <Button size="lg">Large</Button>
        </div>
      </StateBlock>
      <StateBlock label="Disabled">
        <div className="flex flex-wrap gap-3">
          <Button disabled>Primary disabled</Button>
          <Button variant="secondary" disabled>
            Secondary disabled
          </Button>
        </div>
      </StateBlock>
      <StateBlock label="Long content">
        <Button className="max-w-64">This button has a considerably longer label than usual to test wrapping</Button>
      </StateBlock>
    </GallerySection>
  );
}

function CardGallery() {
  return (
    <GallerySection id="card" title="Card">
      <StateBlock label="Default">
        <Card className="max-w-sm">
          <CardHeader>
            <CardTitle>Mehrangarh Fort</CardTitle>
            <CardDescription>One of India&apos;s largest forts, towering over the blue city.</CardDescription>
          </CardHeader>
          <CardContent>
            <p className="text-small text-fg-secondary">Includes an audio guide covering Rathore dynasty history.</p>
          </CardContent>
          <CardFooter>
            <Button size="sm">Add to day</Button>
          </CardFooter>
        </Card>
      </StateBlock>
      <StateBlock label="Loading">
        <Card className="max-w-sm">
          <CardHeader>
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-4 w-full" />
          </CardHeader>
          <CardContent>
            <Skeleton className="h-4 w-1/2" />
          </CardContent>
        </Card>
      </StateBlock>
      <StateBlock label="Empty">
        <Card className="max-w-sm">
          <CardContent className="pt-5 text-center text-small text-fg-tertiary">Nothing here yet.</CardContent>
        </Card>
      </StateBlock>
    </GallerySection>
  );
}

function InputGallery() {
  return (
    <GallerySection id="input" title="Input & Textarea">
      <StateBlock label="Default">
        <Input aria-label="Origin city (default state demo)" placeholder="Where are you starting from?" className="max-w-sm" />
      </StateBlock>
      <StateBlock label="With value">
        <Input aria-label="Origin city (filled state demo)" defaultValue="Delhi" className="max-w-sm" />
      </StateBlock>
      <StateBlock label="Error (aria-invalid)">
        <Input aria-label="Travel date (error state demo)" aria-invalid defaultValue="Feb 30" className="max-w-sm" />
      </StateBlock>
      <StateBlock label="Disabled">
        <Input aria-label="Origin city (disabled state demo)" disabled defaultValue="Locked after freeze" className="max-w-sm" />
      </StateBlock>
      <StateBlock label="Textarea, long content">
        <Textarea
          aria-label="Trip description (long content demo)"
          className="max-w-sm"
          defaultValue="We'd love a trip that mixes iconic forts with a couple of offbeat evenings, keeps mornings light, and leaves room for a splurge night somewhere lake-facing."
        />
      </StateBlock>
    </GallerySection>
  );
}

function AccordionGallery() {
  return (
    <GallerySection id="accordion" title="Accordion">
      <StateBlock label="Collapsed / expanded / long content">
        <Accordion type="single" collapsible defaultValue="item-2" className="max-w-md">
          <AccordionItem value="item-1">
            <AccordionTrigger>Collapsed by default</AccordionTrigger>
            <AccordionContent>Short content.</AccordionContent>
          </AccordionItem>
          <AccordionItem value="item-2">
            <AccordionTrigger>Expanded by default</AccordionTrigger>
            <AccordionContent>
              City order minimizes backtracking; Udaipur gets the one splurge night since it&apos;s the anniversary
              stop, and Jodhpur is scheduled last so the airport transfer is the shortest of the three legs.
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </StateBlock>
    </GallerySection>
  );
}

function DialogGallery() {
  return (
    <GallerySection id="dialog" title="Dialog">
      <StateBlock label="Trigger + open state (click to open)">
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="secondary">Open confirmation</Button>
          </DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Drop City Palace from Day 2?</DialogTitle>
              <DialogDescription>
                This will free up 3 hours in the afternoon. You can always add it back from the &quot;Why?&quot;
                panel.
              </DialogDescription>
            </DialogHeader>
            <div className="flex justify-end gap-2">
              <Button variant="ghost">Cancel</Button>
              <Button variant="destructive">Drop it</Button>
            </div>
          </DialogContent>
        </Dialog>
      </StateBlock>
    </GallerySection>
  );
}

function TabsGallery() {
  return (
    <GallerySection id="tabs" title="Tabs">
      <StateBlock label="Default / second tab active">
        <Tabs defaultValue="itinerary" className="max-w-md">
          <TabsList>
            <TabsTrigger value="itinerary">Itinerary</TabsTrigger>
            <TabsTrigger value="ledger">Budget</TabsTrigger>
            <TabsTrigger value="practical">Practical</TabsTrigger>
          </TabsList>
          <TabsContent value="itinerary">3 days across Jaipur, Udaipur and Jodhpur.</TabsContent>
          <TabsContent value="ledger">Total estimated: ₹52,360.</TabsContent>
          <TabsContent value="practical">Pack light layers for cool desert evenings.</TabsContent>
        </Tabs>
      </StateBlock>
    </GallerySection>
  );
}

function TooltipGallery() {
  return (
    <GallerySection id="tooltip" title="Tooltip" description="Hover or focus the trigger to reveal.">
      <StateBlock label="Default">
        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="secondary" size="sm">
              Hover me
            </Button>
          </TooltipTrigger>
          <TooltipContent>price as of 12 Jul</TooltipContent>
        </Tooltip>
      </StateBlock>
      <StateBlock label="Long content">
        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="secondary" size="sm">
              Hover for long tooltip
            </Button>
          </TooltipTrigger>
          <TooltipContent>
            This tooltip has a much longer message to confirm wrapping stays readable at the max-width.
          </TooltipContent>
        </Tooltip>
      </StateBlock>
    </GallerySection>
  );
}

function SkeletonGallery() {
  return (
    <GallerySection id="skeleton" title="Skeleton">
      <StateBlock label="Line">
        <Skeleton className="h-4 w-64" />
      </StateBlock>
      <StateBlock label="Block">
        <Skeleton className="h-24 w-64" />
      </StateBlock>
      <StateBlock label="Circle">
        <Skeleton className="h-12 w-12 rounded-full" />
      </StateBlock>
    </GallerySection>
  );
}

function BadgeGallery() {
  return (
    <GallerySection id="badge" title="Badge">
      <StateBlock label="All variants">
        <div className="flex flex-wrap gap-2">
          <Badge variant="neutral">Neutral</Badge>
          <Badge variant="indigo">Indigo</Badge>
          <Badge variant="marigold">
            <Star className="h-3 w-3" /> Marigold
          </Badge>
          <Badge variant="verified">Verified</Badge>
          <Badge variant="flag">Flag</Badge>
          <Badge variant="dead">Dead</Badge>
        </div>
      </StateBlock>
    </GallerySection>
  );
}

function SliderGallery() {
  const [value, setValue] = React.useState([5]);
  return (
    <GallerySection id="slider" title="Slider">
      <StateBlock label="Interactive">
        <Slider aria-label="Interactive demo slider" value={value} onValueChange={setValue} min={0} max={10} step={1} className="max-w-sm" />
        <p className="text-caption text-fg-tertiary">Value: {value[0]}</p>
      </StateBlock>
      <StateBlock label="At max">
        <Slider aria-label="At-max demo slider" defaultValue={[10]} min={0} max={10} step={1} className="max-w-sm" />
      </StateBlock>
      <StateBlock label="Disabled">
        <Slider aria-label="Disabled demo slider" defaultValue={[3]} min={0} max={10} step={1} disabled className="max-w-sm" />
      </StateBlock>
    </GallerySection>
  );
}

function ToggleGroupGallery() {
  return (
    <GallerySection id="toggle-group" title="Toggle Group">
      <StateBlock label="Single-select, none active">
        <ToggleGroup type="single" aria-label="Pace">
          <ToggleGroupItem value="relaxed">Relaxed</ToggleGroupItem>
          <ToggleGroupItem value="balanced">Balanced</ToggleGroupItem>
          <ToggleGroupItem value="packed">Packed</ToggleGroupItem>
        </ToggleGroup>
      </StateBlock>
      <StateBlock label="Single-select, active">
        <ToggleGroup type="single" defaultValue="balanced" aria-label="Pace">
          <ToggleGroupItem value="relaxed">Relaxed</ToggleGroupItem>
          <ToggleGroupItem value="balanced">Balanced</ToggleGroupItem>
          <ToggleGroupItem value="packed">Packed</ToggleGroupItem>
        </ToggleGroup>
      </StateBlock>
    </GallerySection>
  );
}

function QuickTapChipGallery() {
  const [group, setGroup] = React.useState<string[]>(["Forts"]);
  return (
    <GallerySection id="quick-tap-chip" title="QuickTapChip">
      <StateBlock label="Unselected / selected / disabled">
        <div className="flex flex-wrap gap-2">
          <QuickTapChip label="Unselected" />
          <QuickTapChip label="Selected" selected />
          <QuickTapChip label="Disabled" disabled />
        </div>
      </StateBlock>
      <StateBlock label="Interactive multi-select group">
        <QuickTapChipGroup
          options={["Forts", "Food", "Crafts", "Nature", "Nightlife"]}
          value={group}
          onChange={setGroup}
          aria-label="Interests"
        />
      </StateBlock>
    </GallerySection>
  );
}

function QuestionCardGallery() {
  return (
    <GallerySection id="question-card" title="QuestionCard">
      <StateBlock label="With quick options">
        <QuestionCard
          question={{ id: "q1", text: "How do you feel about early mornings?", quick_options: ["Love them", "Tolerable", "Never before 9am"] }}
          onAnswer={() => {}}
        />
      </StateBlock>
      <StateBlock label="Free-text only (no quick options)">
        <QuestionCard question={{ id: "q2", text: "Anything else we should know?", quick_options: [] }} onAnswer={() => {}} />
      </StateBlock>
      <StateBlock label="Disabled (submitting)">
        <QuestionCard
          question={{ id: "q3", text: "Any dietary restrictions?", quick_options: ["Vegetarian", "Jain", "None"] }}
          onAnswer={() => {}}
          disabled
        />
      </StateBlock>
    </GallerySection>
  );
}

function WhyExpandableGallery() {
  return (
    <GallerySection id="why-expandable" title="WhyExpandable">
      <StateBlock label="Rationale + links">
        <WhyExpandable
          id="gallery-why-1"
          meta={{
            rationale: "Amber Fort is least crowded right at opening; the elephant-gate queue triples by 10am.",
            links: [{ label: "Official ticket info", url: "https://example.com" }],
          }}
        />
      </StateBlock>
      <StateBlock label="Rationale only">
        <WhyExpandable id="gallery-why-2" meta={{ rationale: "A protected rest block for downtime." }} />
      </StateBlock>
      <StateBlock label="Empty (renders nothing)">
        <div className="text-caption text-fg-tertiary">
          <WhyExpandable id="gallery-why-3" meta={{}} />
          (nothing rendered above — by design)
        </div>
      </StateBlock>
    </GallerySection>
  );
}

function VerificationBadgeGallery() {
  return (
    <GallerySection id="verification-badge" title="VerificationBadge">
      <StateBlock label="All statuses">
        <div className="flex flex-wrap gap-3">
          <VerificationBadge verification={{ status: "verified", checked_at: "2026-07-12T09:00:00Z" }} />
          <VerificationBadge verification={{ status: "stale", checked_at: "2026-05-02T09:00:00Z" }} />
          <VerificationBadge verification={{ status: "unverified", checked_at: null }} />
          <VerificationBadge verification={{ status: "dead", checked_at: "2026-07-09T09:00:00Z" }} />
        </div>
      </StateBlock>
    </GallerySection>
  );
}

function AgentChipGallery() {
  return (
    <GallerySection id="agent-chip" title="AgentChip">
      <StateBlock label="Idle / working / done">
        <div className="flex flex-wrap gap-3">
          <AgentChip agent="stays" label="Stays" status="idle" />
          <AgentChip agent="itinerary" label="Itinerary" status="working" city="Udaipur" />
          <AgentChip agent="food" label="Food" status="done" />
        </div>
      </StateBlock>
    </GallerySection>
  );
}

function DayCardGallery() {
  const day1 = GOLDEN_TRIP.days![0];
  const day2 = GOLDEN_TRIP.days![1];

  return (
    <GallerySection id="day-card" title="DayCard" description="Time-block spine, protected blocks, verification badges and Why? rationale.">
      <StateBlock label="Full day (verified)">
        <DayCard day={day1} />
      </StateBlock>
      <StateBlock label="Full day, stale verification + dead link">
        <DayCard day={day2} />
      </StateBlock>
      <StateBlock label="Loading">
        <SectionSkeleton variant="day-card" />
      </StateBlock>
      <StateBlock label="Long/adversarial content">
        <DayCard day={{ day_number: 99, theme: "Adversarial fixture day", activities: [ADVERSARIAL_ACTIVITY], meals: [] }} />
      </StateBlock>
      <StateBlock label="Mobile (390px)">
        <MobileFrame>
          <DayCard day={day1} />
        </MobileFrame>
      </StateBlock>
    </GallerySection>
  );
}

function StayCardGallery() {
  return (
    <GallerySection id="stay-card" title="StayCard">
      <StateBlock label="Default">
        <StayCard stay={GOLDEN_TRIP.stays![0]} />
      </StateBlock>
      <StateBlock label="Loading">
        <SectionSkeleton variant="stay-card" />
      </StateBlock>
      <StateBlock label="Adversarial content (XSS probe + 300-char Devanagari)">
        <StayCard stay={ADVERSARIAL_STAY} />
      </StateBlock>
      <StateBlock label="Mobile (390px)">
        <MobileFrame>
          <StayCard stay={GOLDEN_TRIP.stays![1]} />
        </MobileFrame>
      </StateBlock>
    </GallerySection>
  );
}

function LedgerTableGallery() {
  return (
    <GallerySection id="ledger-table" title="LedgerTable">
      <StateBlock label="Full data">
        <LedgerTable ledger={GOLDEN_TRIP.ledger!} />
      </StateBlock>
      <StateBlock label="Empty categories">
        <LedgerTable ledger={{ categories: [], total_estimated: 0 }} />
      </StateBlock>
      <StateBlock label="Loading">
        <SectionSkeleton variant="ledger" />
      </StateBlock>
      <StateBlock label="Mobile (390px, horizontal scroll)">
        <MobileFrame>
          <LedgerTable ledger={GOLDEN_TRIP.ledger!} />
        </MobileFrame>
      </StateBlock>
    </GallerySection>
  );
}

function ChecklistItemGallery() {
  const [checked, setChecked] = React.useState(false);
  return (
    <GallerySection id="checklist-item" title="ChecklistItem">
      <StateBlock label="Urgency states (overdue / soon / no deadline)">
        <ul className="flex max-w-md flex-col gap-2">
          <ChecklistItem item={{ task: "Confirm car booking", deadline: "2020-01-01" }} />
          <ChecklistItem item={{ task: "Reconfirm boat ride slot", deadline: "2026-07-25" }} />
          <ChecklistItem item={{ task: "Print Mehrangarh e-ticket", deadline: null }} />
        </ul>
      </StateBlock>
      <StateBlock label="Checked / interactive">
        <ul className="max-w-md">
          <ChecklistItem item={{ task: "Interactive — click to toggle", deadline: null }} checked={checked} onCheckedChange={setChecked} />
        </ul>
      </StateBlock>
    </GallerySection>
  );
}

function TasteDialSliderGallery() {
  const [luxury, setLuxury] = React.useState(6);
  const [iconic, setIconic] = React.useState(4);
  return (
    <GallerySection id="taste-dial-slider" title="TasteDialSlider" description="Dial polarity: 0=luxury/iconic, 10=authenticity/offbeat.">
      <StateBlock label="Luxury ↔ Authenticity (interactive)">
        <TasteDialSlider label="Luxury vs. authenticity" poleZeroLabel="Luxury" poleTenLabel="Authenticity" value={luxury} onValueChange={setLuxury} className="max-w-sm" />
      </StateBlock>
      <StateBlock label="Iconic ↔ Offbeat (interactive)">
        <TasteDialSlider label="Iconic vs. offbeat" poleZeroLabel="Iconic" poleTenLabel="Offbeat" value={iconic} onValueChange={setIconic} className="max-w-sm" />
      </StateBlock>
      <StateBlock label="Disabled">
        <TasteDialSlider label="Locked after freeze" poleZeroLabel="Iconic" poleTenLabel="Offbeat" value={4} onValueChange={() => {}} disabled className="max-w-sm" />
      </StateBlock>
    </GallerySection>
  );
}

function SectionSkeletonGallery() {
  return (
    <GallerySection id="section-skeleton" title="SectionSkeleton">
      <StateBlock label="day-card">
        <SectionSkeleton variant="day-card" />
      </StateBlock>
      <StateBlock label="stay-card">
        <SectionSkeleton variant="stay-card" />
      </StateBlock>
      <StateBlock label="ledger">
        <SectionSkeleton variant="ledger" />
      </StateBlock>
      <StateBlock label="line">
        <SectionSkeleton variant="line" className="max-w-sm" />
      </StateBlock>
    </GallerySection>
  );
}

function RouteMapGallery() {
  return (
    <GallerySection id="route-map" title="RouteMap" description="MapLibre GL, lazy-loaded; falls back to a static ordered list if tiles don't load within 3s.">
      <StateBlock label="Default route">
        <RouteMapLazy citySequence={GOLDEN_TRIP.at_a_glance!.city_sequence!} days={GOLDEN_TRIP.days!.map((d) => ({ day_number: d.day_number, city_id: d.city_id }))} />
      </StateBlock>
      <StateBlock label="Fallback (unresolvable city names)">
        <RouteMapLazy citySequence={["Nowhereville", "Unknown Town"]} />
      </StateBlock>
      {/* Deliberately not a third live MapLibre instance here — each one is a
          genuinely expensive WebGL context (~3s of scripting, confirmed via
          Lighthouse's bootup-time audit), and RouteMap's own layout is
          already viewport-fluid (see the "Default route" instance above,
          which is exercised at 390px by the dedicated Playwright responsive
          suite). A second live map on this page would only tax the gallery's
          own Lighthouse score, not prove anything new. */}
      <StateBlock label="Mobile (390px) — same component, verified by tests/e2e/responsive.spec.ts">
        <MobileFrame>
          <SectionSkeleton variant="stay-card" className="aspect-video w-full" />
        </MobileFrame>
      </StateBlock>
    </GallerySection>
  );
}

function PromptComposerGallery() {
  const [value, setValue] = React.useState("");
  return (
    <GallerySection id="prompt-composer" title="PromptComposer + PersonaChipRow" description="Phase 7 landing intake — rotating placeholders, persona chips append rather than replace.">
      <StateBlock label="Default (empty)">
        <div className="max-w-xl rounded-[var(--radius-hero)] bg-indigo-700 p-6">
          <PromptComposer value={value} onChange={setValue} onSubmit={() => {}} />
          <PersonaChipRow className="mt-4" onAppend={(t) => setValue((v) => (v ? `${v} ${t}` : t))} />
        </div>
      </StateBlock>
      <StateBlock label="Mobile (390px)">
        <MobileFrame>
          <div className="rounded-[var(--radius-hero)] bg-indigo-700 p-4">
            <PromptComposer value="" onChange={() => {}} onSubmit={() => {}} />
          </div>
        </MobileFrame>
      </StateBlock>
    </GallerySection>
  );
}

function AdvisoryBannerGallery() {
  return (
    <GallerySection id="advisory-banner" title="AdvisoryBanner" description="Seasonal warnings, degradation notices, offline/reconnect — never a modal.">
      <StateBlock label="Marigold (seasonal warning)">
        <AdvisoryBanner tone="marigold" icon="warning" title="Heads up on timing">
          Late-April dates put you right at the start of the pre-monsoon heat.
        </AdvisoryBanner>
      </StateBlock>
      <StateBlock label="Neutral (info / reconnect)">
        <AdvisoryBanner tone="neutral" icon="reconnect" title="Reconnecting…">
          Your connection dropped — retrying automatically.
        </AdvisoryBanner>
      </StateBlock>
      <StateBlock label="Neutral (offline)">
        <AdvisoryBanner tone="neutral" icon="offline" title="You're offline">
          Your answers are saved and will send automatically once you&apos;re back online.
        </AdvisoryBanner>
      </StateBlock>
      <StateBlock label="Danger">
        <AdvisoryBanner tone="danger" icon="warning" title="Couldn't load">
          Try again in a moment.
        </AdvisoryBanner>
      </StateBlock>
    </GallerySection>
  );
}

function AnsweredSummaryRowGallery() {
  return (
    <GallerySection id="answered-summary-row" title="AnsweredSummaryRow" description="A collapsed clarify question — editable until PROFILE_FREEZE.">
      <StateBlock label="Standard answer">
        <AnsweredSummaryRow questionText="Relaxed, balanced, or packed pace?" answerLabel="Balanced" onEdit={() => {}} />
      </StateBlock>
      <StateBlock label="Inferred confirmation">
        <AnsweredSummaryRow
          questionText="We're assuming non-vegetarian is fine for the group — correct?"
          answerLabel="Yes, correct"
          isConfirmation
          onEdit={() => {}}
        />
      </StateBlock>
      <StateBlock label="Not editable (post-freeze)">
        <AnsweredSummaryRow questionText="When are you thinking of travelling?" answerLabel="Late Dec, 5 nights" editable={false} />
      </StateBlock>
    </GallerySection>
  );
}

function DayNavGallery() {
  const [active, setActive] = React.useState(1);
  return (
    <GallerySection id="day-nav" title="DayNav" description="Sticky day-nav — horizontal rail on mobile, side rail on desktop; scroll-spy via useScrollSpyDays.">
      <StateBlock label="Default">
        <DayNav dayNumbers={[1, 2, 3]} activeDay={active} onSelect={setActive} className="!static !mx-0 !border-0 !bg-transparent !p-0 !backdrop-blur-none" />
      </StateBlock>
    </GallerySection>
  );
}

function PlanHeroGallery() {
  return (
    <GallerySection id="plan-hero" title="PlanHero" description="Trip at a Glance — theme, route, budget-vs-estimate, best single decision.">
      <StateBlock label="Default">
        <PlanHero atAGlance={GOLDEN_TRIP.at_a_glance!} ledger={GOLDEN_TRIP.ledger} />
      </StateBlock>
    </GallerySection>
  );
}

function WhyThisPlanGallery() {
  return (
    <GallerySection id="why-this-plan" title="WhyThisPlan" description="The reasoning layer — rejected options render struck-through, then explained.">
      <StateBlock label="Default">
        <WhyThisPlan reasoning={GOLDEN_TRIP.reasoning!} />
      </StateBlock>
    </GallerySection>
  );
}

function PersonalityCardGallery() {
  const [open, setOpen] = React.useState(false);
  return (
    <GallerySection id="personality-card" title="PersonalityCard" description="Deterministic archetype from the taste vector; PNG export via html-to-image.">
      <StateBlock label="Trigger">
        <Button onClick={() => setOpen(true)}>Open personality card</Button>
        <PersonalityCard profile={GOLDEN_PROFILE} open={open} onOpenChange={setOpen} />
      </StateBlock>
    </GallerySection>
  );
}

function SchemaFieldGallery() {
  return (
    <GallerySection id="schema-field" title="SchemaField" description="Generic, kind-driven field renderer for the structured detail panel — every FieldKind has a branch, plus a fallback for anything unclassified.">
      <StateBlock label="Dial">
        <SchemaField
          field={{ path: "taste.iconic_offbeat_dial", key: "iconic_offbeat_dial", groupKey: "taste", title: "Iconic Offbeat Dial", kind: "dial", poleZeroLabel: "Iconic", poleTenLabel: "Offbeat" }}
          value={4}
          provenance="explicit"
          onChange={() => {}}
        />
      </StateBlock>
      <StateBlock label="Enum (single)">
        <SchemaField
          field={{ path: "taste.pace", key: "pace", groupKey: "taste", title: "Pace", kind: "enum-single", enumOptions: ["relaxed", "balanced", "packed"] }}
          value="balanced"
          provenance="explicit"
          onChange={() => {}}
        />
      </StateBlock>
      <StateBlock label="Enum (multi)">
        <SchemaField
          field={{ path: "party.dietary", key: "dietary", groupKey: "party", title: "Dietary", kind: "enum-multi", enumOptions: ["veg", "non_veg", "jain", "vegan"] }}
          value={["non_veg"]}
          provenance="explicit"
          onChange={() => {}}
        />
      </StateBlock>
      <StateBlock label="Unknown (generic fallback)">
        <SchemaField
          field={{ path: "party.mystery_field", key: "mystery_field", groupKey: "party", title: "Mystery Field", kind: "unknown" }}
          value={null}
          provenance="unknown"
          onChange={() => {}}
        />
      </StateBlock>
    </GallerySection>
  );
}

function RevisionComposerGallery() {
  return (
    <GallerySection id="revision-composer" title="RevisionComposer" description="Persistent composer docked under the plan — quick-action chips, booking-intent non-goal handling.">
      <StateBlock label="Default">
        <div className="relative max-w-2xl rounded-[var(--radius-card)] border border-border-subtle">
          <RevisionComposer tripId="gallery-demo" className="static border-t-0" />
        </div>
      </StateBlock>
    </GallerySection>
  );
}

export default function GalleryPage() {
  if (process.env.NODE_ENV === "production" && process.env.NEXT_PUBLIC_ENABLE_GALLERY !== "true") {
    notFound();
  }

  return (
    <main className="mx-auto w-full min-w-0 max-w-5xl px-4 pb-24">
      <header className="pt-8">
        <p className="inline-flex items-center gap-1 text-caption text-fg-tertiary">
          <MapPin className="h-3 w-3" aria-hidden="true" /> Dev-only route
        </p>
        <h1 className="text-display text-fg-primary">Component Gallery</h1>
        <p className="mt-2 max-w-2xl text-body text-fg-secondary">
          Every themed component, driven entirely by fixture data — zero backend required (phase-6 §4.4).
        </p>
      </header>

      <GalleryNav />

      {/* First few sections render eagerly (already in/near the initial
          viewport); everything below is mount-gated on scroll proximity so
          a 25-section kitchen-sink page doesn't hydrate ~100 component
          instances on first load (confirmed via Lighthouse: this was the
          dominant TBT cost after MapLibre's own gating). */}
      <ArchFrameGallery />
      <PatternSurfaceGallery />
      <ButtonGallery />
      <LazyMount id="card">
        <CardGallery />
      </LazyMount>
      <LazyMount id="input">
        <InputGallery />
      </LazyMount>
      <LazyMount id="accordion">
        <AccordionGallery />
      </LazyMount>
      <LazyMount id="dialog">
        <DialogGallery />
      </LazyMount>
      <LazyMount id="tabs">
        <TabsGallery />
      </LazyMount>
      <LazyMount id="tooltip">
        <TooltipGallery />
      </LazyMount>
      <LazyMount id="skeleton">
        <SkeletonGallery />
      </LazyMount>
      <LazyMount id="badge">
        <BadgeGallery />
      </LazyMount>
      <LazyMount id="slider">
        <SliderGallery />
      </LazyMount>
      <LazyMount id="toggle-group">
        <ToggleGroupGallery />
      </LazyMount>
      <LazyMount id="quick-tap-chip">
        <QuickTapChipGallery />
      </LazyMount>
      <LazyMount id="question-card">
        <QuestionCardGallery />
      </LazyMount>
      <LazyMount id="why-expandable">
        <WhyExpandableGallery />
      </LazyMount>
      <LazyMount id="verification-badge">
        <VerificationBadgeGallery />
      </LazyMount>
      <LazyMount id="agent-chip">
        <AgentChipGallery />
      </LazyMount>
      <LazyMount id="day-card">
        <DayCardGallery />
      </LazyMount>
      <LazyMount id="stay-card">
        <StayCardGallery />
      </LazyMount>
      <LazyMount id="ledger-table">
        <LedgerTableGallery />
      </LazyMount>
      <LazyMount id="checklist-item">
        <ChecklistItemGallery />
      </LazyMount>
      <LazyMount id="taste-dial-slider">
        <TasteDialSliderGallery />
      </LazyMount>
      <LazyMount id="section-skeleton">
        <SectionSkeletonGallery />
      </LazyMount>
      <LazyMount id="route-map">
        <RouteMapGallery />
      </LazyMount>
      <LazyMount id="prompt-composer">
        <PromptComposerGallery />
      </LazyMount>
      <LazyMount id="advisory-banner">
        <AdvisoryBannerGallery />
      </LazyMount>
      <LazyMount id="answered-summary-row">
        <AnsweredSummaryRowGallery />
      </LazyMount>
      <LazyMount id="day-nav">
        <DayNavGallery />
      </LazyMount>
      <LazyMount id="plan-hero">
        <PlanHeroGallery />
      </LazyMount>
      <LazyMount id="why-this-plan">
        <WhyThisPlanGallery />
      </LazyMount>
      <LazyMount id="personality-card">
        <PersonalityCardGallery />
      </LazyMount>
      <LazyMount id="schema-field">
        <SchemaFieldGallery />
      </LazyMount>
      <LazyMount id="revision-composer">
        <RevisionComposerGallery />
      </LazyMount>
    </main>
  );
}

function ArchFrameGallery() {
  return (
    <GallerySection id="arch-frame" title="ArchFrame" description="Jharokha-arch clip-path, shared across StayCard and imagery.">
      <StateBlock label="Arch variant">
        <ArchFrame src="/stay-placeholder.svg" alt="Hotel Pearl Palace" className="aspect-[4/5] w-40" priority />
      </StateBlock>
      <StateBlock label="Rounded fallback variant">
        <ArchFrame src="/stay-placeholder.svg" alt="Pal Haveli" variant="rounded" className="aspect-[4/5] w-40" />
      </StateBlock>
      <StateBlock label="Long alt text (a11y)">
        <ArchFrame
          src="/stay-placeholder.svg"
          alt="A heritage haveli inside the Pink City walls with a rooftop restaurant overlooking the clock tower market"
          className="aspect-[4/5] w-40"
        />
      </StateBlock>
    </GallerySection>
  );
}

function PatternSurfaceGallery() {
  return (
    <GallerySection id="pattern-surface" title="PatternSurface" description="Block-print motif, 3-5% opacity decorative background.">
      <StateBlock label="Default (4%)">
        <div className="relative h-24 w-full max-w-sm overflow-hidden rounded-[var(--radius-card)] bg-surface-sunken">
          <PatternSurface />
        </div>
      </StateBlock>
      <StateBlock label="Higher opacity (for visibility in this demo)">
        <div className="relative h-24 w-full max-w-sm overflow-hidden rounded-[var(--radius-card)] bg-surface-sunken">
          <PatternSurface opacity={0.15} />
        </div>
      </StateBlock>
      <StateBlock label="On indigo surface">
        <div className="relative h-24 w-full max-w-sm overflow-hidden rounded-[var(--radius-card)] bg-surface-indigo">
          <PatternSurface opacity={0.12} color="white" />
        </div>
      </StateBlock>
    </GallerySection>
  );
}
