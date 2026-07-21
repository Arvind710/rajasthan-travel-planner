"use client";

import * as React from "react";
import { motion, AnimatePresence } from "motion/react";
import { Compass } from "lucide-react";
import { QuestionCard } from "@/components/product/question-card";
import { AnsweredSummaryRow } from "@/components/product/answered-summary-row";
import { AdvisoryBanner } from "@/components/product/advisory-banner";
import { usePlanStore } from "@/lib/plan-store";
import { usePrefersReducedMotion } from "@/lib/use-reduced-motion";
import { useOnlineStatus } from "@/lib/use-online-status";
import { sendTripMessage } from "@/lib/trip-actions";
import { useProfileDraftStore } from "@/lib/profile-draft-store";
import type { QuestionItem } from "@/lib/types/events";

/** Text heuristic for "inferred value confirmation" styling — the QuestionItem schema (id/text/quick_options) has no discriminator field, and the real ClarifyHandler phrases these as "We're assuming X -- correct?" (backend/app/agents/clarify.py). Purely presentational; never changes how the answer is processed. */
function isConfirmationStyle(text: string): boolean {
  return /we're assuming|we are assuming/i.test(text) || /correct\?$/i.test(text.trim());
}

interface AnsweredEntry {
  question: QuestionItem;
  answerLabel: string;
  round: number;
}

// Honest rotating copy for the gap after a round is submitted. The backend is
// re-reading the answers and deciding whether it needs one more round or is
// ready to start planning — so these are true for BOTH outcomes (never
// "mapping your route", which would be a lie if another question is coming).
const HANDOFF_LINES = ["Reading your answers…", "Working out the best plan for you…", "Almost there…"];
const HANDOFF_ROTATE_MS = 2400;

/**
 * The between-rounds / handoff-to-planning moment. Answering the last question
 * used to leave the screen frozen on the collapsed summary rows with no sign
 * the app was still working (and, at a round boundary, questions would later
 * "pop up" out of nowhere). This animated panel makes the wait legible: it
 * appears the instant a round is sent and is cleared by the parent the moment
 * the next questions merge in or the generation theatre takes over.
 */
function ClarifyHandoff({ reducedMotion }: { reducedMotion: boolean }) {
  const [lineIndex, setLineIndex] = React.useState(0);

  React.useEffect(() => {
    if (reducedMotion) return;
    const id = window.setInterval(() => setLineIndex((i) => (i + 1) % HANDOFF_LINES.length), HANDOFF_ROTATE_MS);
    return () => window.clearInterval(id);
  }, [reducedMotion]);

  return (
    <motion.div
      layout
      initial={reducedMotion ? undefined : { opacity: 0, y: 12 }}
      animate={reducedMotion ? undefined : { opacity: 1, y: 0 }}
      transition={{ duration: 0.3, ease: [0.22, 0.61, 0.36, 1] }}
      className="flex items-center gap-4 rounded-[var(--radius-card)] border border-border-subtle bg-surface-indigo-soft px-4 py-4"
    >
      <span className="relative flex h-11 w-11 flex-none items-center justify-center">
        {!reducedMotion && (
          <motion.span
            aria-hidden="true"
            className="absolute inset-0 rounded-full bg-indigo-600/20"
            animate={{ scale: [1, 1.3, 1], opacity: [0.7, 0, 0.7] }}
            transition={{ duration: 2, ease: "easeInOut", repeat: Infinity }}
          />
        )}
        <span className="relative flex h-9 w-9 items-center justify-center rounded-full bg-indigo-700 text-fg-inverse">
          <Compass className="h-5 w-5" aria-hidden="true" />
        </span>
      </span>
      <div className="min-w-0">
        <p className="text-caption font-semibold uppercase tracking-widest text-indigo-700">Building your plan</p>
        <AnimatePresence mode="wait" initial={false}>
          <motion.p
            key={reducedMotion ? "static" : lineIndex}
            aria-live="polite"
            className="mt-0.5 text-body text-fg-primary"
            initial={reducedMotion ? undefined : { opacity: 0, y: 6 }}
            animate={reducedMotion ? undefined : { opacity: 1, y: 0 }}
            exit={reducedMotion ? undefined : { opacity: 0, y: -6 }}
            transition={{ duration: 0.3, ease: [0.22, 0.61, 0.36, 1] }}
          >
            {reducedMotion ? HANDOFF_LINES[0] : HANDOFF_LINES[lineIndex]}
          </motion.p>
        </AnimatePresence>
      </div>
    </motion.div>
  );
}

export interface ClarifyFlowProps {
  tripId: string;
  onAdvanceFixture: () => void;
  className?: string;
}

/**
 * The clarify moment (phase-7 §4.2): a stack of QuestionCards (staggered
 * entrance) that collapse to editable AnsweredSummaryRows, across up to two
 * rounds, plus the seasonal-warning advisory banner. Every question in the
 * union of all rounds seen so far stays visible and editable — nothing
 * disappears just because a new round arrived.
 */
export function ClarifyFlow({ tripId, onAdvanceFixture, className }: ClarifyFlowProps) {
  const questionRound = usePlanStore((s) => s.questionRound);
  const notices = usePlanStore((s) => s.notices);
  const setProfileField = useProfileDraftStore((s) => s.setField);
  const reducedMotion = usePrefersReducedMotion();
  const online = useOnlineStatus();

  const [seenQuestions, setSeenQuestions] = React.useState<Array<{ question: QuestionItem; round: number }>>([]);
  const [answered, setAnswered] = React.useState<Record<string, AnsweredEntry>>({});
  const [editingId, setEditingId] = React.useState<string | null>(null);
  const [submittingId, setSubmittingId] = React.useState<string | null>(null);
  // True from the moment a whole round is sent until the backend responds —
  // either by merging the next round's questions (effect below clears it) or
  // by freezing the profile, at which point the parent swaps this whole view
  // for the generation theatre. Drives the ClarifyHandoff panel so the wait is
  // never a frozen screen.
  const [awaitingReply, setAwaitingReply] = React.useState(false);
  const lastMergedRoundRef = React.useRef(0);
  type AnswerPayload = { quickOptions?: string[]; freeText?: string; youDecide?: boolean };
  // Synchronous mirror of the answers collected so far (state updates are
  // async, and round-completion has to be decided in the same tick a click
  // lands) — keyed by question id, carrying the payload so the combined
  // round message can be rebuilt from it.
  const answersRef = React.useRef<Map<string, { question: QuestionItem; round: number; payload: AnswerPayload; answerLabel: string }>>(
    new Map(),
  );
  // Rounds whose combined answer has already been sent to the backend. The
  // backend treats a single message as the whole round's answer and advances
  // (backend/app/orchestrator/states.py::ClarifyHandler), so a round must be
  // sent exactly once — after every question in it is answered — never once
  // per question (that made it advance after the *first* answer, dropping the
  // rest).
  const sentRoundsRef = React.useRef<Set<number>>(new Set());
  const pendingOfflineRef = React.useRef<Array<{ question: QuestionItem; round: number; payload: AnswerPayload }>>([]);
  const wasOfflineRef = React.useRef(!online);

  React.useEffect(() => {
    if (!questionRound || questionRound.round <= lastMergedRoundRef.current) return;
    lastMergedRoundRef.current = questionRound.round;
    // The next round has arrived — stop showing the handoff panel and reveal
    // its questions.
    setAwaitingReply(false);
    setSeenQuestions((prev) => {
      const known = new Set(prev.map((s) => s.question.id));
      const additions = questionRound.questions.filter((q) => !known.has(q.id)).map((question) => ({ question, round: questionRound.round }));
      return [...prev, ...additions];
    });
  }, [questionRound]);

  const answerLabelFor = (payload: { quickOptions?: string[]; freeText?: string; youDecide?: boolean }): string => {
    if (payload.youDecide) return "You decide";
    if (payload.quickOptions?.length) return payload.quickOptions.join(", ");
    return payload.freeText ?? "";
  };

  // Combine a whole round's answers into ONE message. The backend re-extracts
  // a profile from the free text (backend/app/agents/intent.py), so the
  // question text is included alongside each answer to keep the mapping
  // unambiguous. If the traveller left the entire round to us, send a bare
  // "you decide" so the backend's persona-default path fires
  // (clarify.is_you_decide + apply_you_decide); a mixed round can't use that
  // shortcut, so its "you decide" slots are phrased in-line and simply stay
  // unknown (they resurface next round or fall to the freeze-time defaults).
  const buildRoundMessage = (entries: Array<{ question: QuestionItem; payload: AnswerPayload; answerLabel: string }>): string => {
    if (entries.length > 0 && entries.every((e) => e.payload.youDecide)) return "you decide";
    return entries
      .map((e) => (e.payload.youDecide ? `${e.question.text} — you can decide this one for us.` : `${e.question.text} — ${e.answerLabel}`))
      .join("\n");
  };

  const handleAnswer = async (question: QuestionItem, round: number, payload: AnswerPayload) => {
    if (!navigator.onLine) {
      // Queue rather than fail — the QuestionCard's own free-text input
      // isn't cleared on submit, so the typed answer stays visible; this
      // just remembers the *structured* answer to replay once reconnected.
      pendingOfflineRef.current.push({ question, round, payload });
      return;
    }

    const answerLabel = answerLabelFor(payload);
    // Record locally first (both the sync ref used for round-completion math
    // and the render state) — nothing goes to the backend until the round is
    // complete.
    answersRef.current.set(question.id, { question, round, payload, answerLabel });
    setAnswered((prev) => ({ ...prev, [question.id]: { question, answerLabel, round } }));
    setProfileField(`clarify.${question.id}`, answerLabel);
    setEditingId(null);

    // Only the round currently being asked can be completed-and-sent; a
    // re-edit of an already-sent earlier round must never re-fire.
    if (round !== lastMergedRoundRef.current || sentRoundsRef.current.has(round)) return;

    const roundQuestionIds = seenQuestions.filter((s) => s.round === round).map((s) => s.question.id);
    const roundComplete = roundQuestionIds.length > 0 && roundQuestionIds.every((id) => answersRef.current.has(id));
    if (!roundComplete) return;

    // Round complete: send its combined answer exactly once, then (fixture
    // mode) resume the SSE pump that paused on this round's question frame.
    sentRoundsRef.current.add(round);
    const roundEntries = roundQuestionIds
      .map((id) => answersRef.current.get(id))
      .filter((e): e is NonNullable<typeof e> => e !== undefined);
    const messageText = buildRoundMessage(roundEntries);

    setSubmittingId(question.id);
    try {
      await sendTripMessage(tripId, messageText);
    } finally {
      setSubmittingId(null);
    }
    // The round is on its way to the backend; show the handoff panel until the
    // next round merges or the theatre takes over.
    setAwaitingReply(true);
    onAdvanceFixture();
  };

  // EV-P7-05 (EC-H-12): reconnecting auto-flushes anything queued while
  // offline — zero data loss, no user action needed beyond being back online.
  React.useEffect(() => {
    if (online && wasOfflineRef.current) {
      const pending = pendingOfflineRef.current;
      pendingOfflineRef.current = [];
      for (const p of pending) void handleAnswer(p.question, p.round, p.payload);
    }
    wasOfflineRef.current = !online;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [online]);

  const seasonalNotices = notices.filter((n) => n.code === "SEASONAL_WARNING");

  const cardMotionProps = reducedMotion
    ? {}
    : {
        initial: { opacity: 0, y: 12 },
        animate: { opacity: 1, y: 0 },
        exit: { opacity: 0 },
        transition: { duration: 0.25, ease: [0.22, 0.61, 0.36, 1] as const },
      };

  return (
    <div className={className}>
      <div className="mx-auto flex w-full max-w-xl flex-col gap-6 px-4 py-10 sm:px-0">
        <div>
          <p className="text-caption font-semibold uppercase tracking-widest text-indigo-700">A couple of questions</p>
          <h1 className="mt-1 text-h1 text-fg-primary">Help us get this right</h1>
          <p className="mt-1 text-small text-fg-secondary">
            Only what actually changes the plan. Answer, tap &quot;you decide&quot;, or edit anything below until we lock things in.
          </p>
        </div>

        {seasonalNotices.map((notice, i) => (
          <AdvisoryBanner key={`${notice.code}-${i}`} tone="marigold" icon="warning" title="Heads up on timing">
            {notice.message}
          </AdvisoryBanner>
        ))}

        {!online && (
          <AdvisoryBanner tone="neutral" icon="offline" title="You're offline">
            Your answers are saved and will send automatically the moment you&apos;re back online.
          </AdvisoryBanner>
        )}

        <ul className="flex flex-col gap-3" aria-label="Clarifying questions">
          <AnimatePresence initial={false}>
            {seenQuestions.map(({ question, round }, index) => {
              const entry = answered[question.id];
              const isEditing = editingId === question.id;

              if (entry && !isEditing) {
                return (
                  <motion.li key={question.id} layout {...cardMotionProps}>
                    <AnsweredSummaryRow
                      questionText={question.text}
                      answerLabel={entry.answerLabel}
                      isConfirmation={isConfirmationStyle(question.text)}
                      onEdit={() => setEditingId(question.id)}
                    />
                  </motion.li>
                );
              }

              return (
                <motion.li
                  key={question.id}
                  layout
                  {...cardMotionProps}
                  transition={reducedMotion ? undefined : { duration: 0.25, delay: index * 0.06, ease: [0.22, 0.61, 0.36, 1] }}
                >
                  <QuestionCard
                    question={question}
                    disabled={submittingId === question.id}
                    onAnswer={(payload) => handleAnswer(question, round, payload)}
                  />
                </motion.li>
              );
            })}
          </AnimatePresence>
        </ul>

        <AnimatePresence>{awaitingReply && <ClarifyHandoff key="handoff" reducedMotion={reducedMotion} />}</AnimatePresence>
      </div>
    </div>
  );
}
