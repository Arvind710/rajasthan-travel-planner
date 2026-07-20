"use client";

import * as React from "react";
import { motion, AnimatePresence } from "motion/react";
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
  const lastMergedRoundRef = React.useRef(0);
  const advancedRoundsRef = React.useRef<Set<number>>(new Set());
  type AnswerPayload = { quickOptions?: string[]; freeText?: string; youDecide?: boolean };
  const pendingOfflineRef = React.useRef<Array<{ question: QuestionItem; round: number; payload: AnswerPayload }>>([]);
  const wasOfflineRef = React.useRef(!online);

  React.useEffect(() => {
    if (!questionRound || questionRound.round <= lastMergedRoundRef.current) return;
    lastMergedRoundRef.current = questionRound.round;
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

  const handleAnswer = async (question: QuestionItem, round: number, payload: AnswerPayload) => {
    if (!navigator.onLine) {
      // Queue rather than fail — the QuestionCard's own free-text input
      // isn't cleared on submit, so the typed answer stays visible; this
      // just remembers the *structured* answer to replay once reconnected.
      pendingOfflineRef.current.push({ question, round, payload });
      return;
    }

    const answerLabel = answerLabelFor(payload);
    const messageText = payload.youDecide ? "you decide" : answerLabel;
    setSubmittingId(question.id);
    try {
      await sendTripMessage(tripId, messageText);
      setAnswered((prev) => ({ ...prev, [question.id]: { question, answerLabel, round } }));
      setProfileField(`clarify.${question.id}`, answerLabel);
      setEditingId(null);
    } finally {
      setSubmittingId(null);
    }

    // Fixture mode: the SSE pump paused after emitting this round's question
    // frame. Resume it once every question in the round has an answer for
    // the first time — re-editing an already-completed round's answer must
    // never re-trigger the pump (it would skip extra frames). Deliberately
    // reads `seenQuestions`/`answered` directly (this render's values)
    // rather than via a setState updater callback: React 19 StrictMode
    // double-invokes updater functions to test purity, which would call
    // `onAdvanceFixture()` (a real side effect) twice — the "already
    // advanced" guard only protects against re-entry *between* handleAnswer
    // calls, not within two synchronous invocations of the same updater.
    if (round === lastMergedRoundRef.current && !advancedRoundsRef.current.has(round)) {
      const roundQuestionIds = seenQuestions.filter((s) => s.round === round).map((s) => s.question.id);
      const willBeAnswered = new Set([...Object.keys(answered), question.id]);
      const roundComplete = roundQuestionIds.every((id) => willBeAnswered.has(id));
      if (roundComplete) {
        advancedRoundsRef.current.add(round);
        onAdvanceFixture();
      }
    }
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
      </div>
    </div>
  );
}
