"use client";

import * as React from "react";
import type { QuestionItem } from "@/lib/types/events";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { QuickTapChipGroup } from "@/components/product/quick-tap-chip";

export interface QuestionCardProps {
  question: QuestionItem;
  onAnswer: (answer: { questionId: string; quickOptions?: string[]; freeText?: string; youDecide?: boolean }) => void;
  disabled?: boolean;
}

/** A single clarify-round question: quick-tap chips, free-text fallback, and a "you decide" escape hatch. */
export function QuestionCard({ question, onAnswer, disabled }: QuestionCardProps) {
  const [selected, setSelected] = React.useState<string[]>([]);
  const [freeText, setFreeText] = React.useState("");
  const textId = React.useId();

  const submitQuick = () => {
    if (selected.length === 0) return;
    onAnswer({ questionId: question.id, quickOptions: selected });
  };

  const submitFreeText = (e: React.FormEvent) => {
    e.preventDefault();
    if (!freeText.trim()) return;
    onAnswer({ questionId: question.id, freeText: freeText.trim() });
  };

  return (
    <Card className="max-w-xl">
      <CardHeader>
        <CardTitle className="text-h2">{question.text}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {(question.quick_options?.length ?? 0) > 0 && (
          <>
            <QuickTapChipGroup
              options={question.quick_options ?? []}
              value={selected}
              onChange={setSelected}
              aria-label={`Quick answers for: ${question.text}`}
            />
            <Button variant="primary" size="md" disabled={disabled || selected.length === 0} onClick={submitQuick} className="self-start">
              Continue
            </Button>
          </>
        )}

        <form onSubmit={submitFreeText} className="flex flex-col gap-2">
          <label htmlFor={textId} className="text-caption text-fg-tertiary">
            Or tell us in your own words
          </label>
          <Textarea
            id={textId}
            value={freeText}
            onChange={(e) => setFreeText(e.target.value)}
            placeholder="Type a free-text answer…"
            disabled={disabled}
            rows={2}
          />
          <Button type="submit" variant="secondary" size="sm" disabled={disabled || !freeText.trim()} className="self-start">
            Send answer
          </Button>
        </form>

        <Button
          type="button"
          variant="link"
          size="sm"
          disabled={disabled}
          onClick={() => onAnswer({ questionId: question.id, youDecide: true })}
          className="self-start text-marigold-text"
        >
          You decide for me
        </Button>
      </CardContent>
    </Card>
  );
}
