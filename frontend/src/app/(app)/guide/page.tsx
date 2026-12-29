"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { ButtonLink, Empty, Notice, Panel, SearchBox } from "@/components/ui";
import { QUESTIONS, STEPS, WORDS } from "@/lib/guide";

export default function GuidePage() {
  const [text, setText] = useState("");
  const needle = text.trim().toLowerCase();
  const has = (...parts: string[]) => !needle || parts.some((x) => x.toLowerCase().includes(needle));
  const steps = STEPS.map((s, i) => ({ ...s, number: i + 1 })).filter((s) => has(s.title, s.text));
  const questions = QUESTIONS.filter((q) => has(q.question, q.answer, q.page));
  const words = WORDS.filter((w) => has(w.term, w.text));
  return (
    <>
      <PageHeader general title="Guide" subtitle="What to do first, where to look, and what the words and numbers mean" />
      <SearchBox className="mb-4 max-w-md" placeholder="Search the guide, for example P95" value={text} onChange={setText} />
      {!steps.length && !questions.length && !words.length && <div className="panel"><Empty title="Nothing matches">Try another word.</Empty></div>}
      <div className="space-y-4">
        {steps.length > 0 && (
          <Panel title="Step by step" note="Seven steps from nothing to an agent you can rely on">
            <ol className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
              {steps.map((s) => (
                <li key={s.title} className="flex flex-col rounded-lg border border-line bg-raised/50 p-4">
                  <p className="flex items-center gap-3 font-semibold"><span className="num grid size-7 shrink-0 place-items-center rounded-full bg-gold text-sm text-[#1c1202]">{s.number}</span>{s.title}</p>
                  <p className="mt-2 flex-1 text-[13px] text-soft">{s.text}</p>
                  <ButtonLink small variant="ghost" href={s.href} className="mt-2 -ml-2.5 self-start !text-gold-hi">{s.action}</ButtonLink>
                </li>
              ))}
            </ol>
          </Panel>
        )}
        {questions.length > 0 && (
          <Panel title="Where do I find out?">
            <ul className="grid gap-x-8 md:grid-cols-2">
              {questions.map((q) => (
                <li key={q.question} className="border-b border-line/70 py-3">
                  <p className="font-medium">{q.question}</p>
                  <p className="mt-0.5 text-[13px] text-soft">{q.answer}</p>
                  <Link href={q.href} className="mt-1.5 inline-flex items-center gap-1.5 rounded-sm text-[13px] text-gold-hi hover:underline">{q.page}<ArrowRight className="size-3.5" aria-hidden /></Link>
                </li>
              ))}
            </ul>
          </Panel>
        )}
        {(["Words", "Numbers"] as const).map((group) => {
          const mine = words.filter((w) => w.group === group);
          return mine.length > 0 && (
            <Panel key={group} title={group}>
              <dl className="grid gap-x-8 md:grid-cols-2">
                {mine.map((w) => <div key={w.term} className="border-b border-line/70 py-3"><dt className="font-medium">{w.term}</dt><dd className="mt-0.5 text-[13px] text-soft">{w.text}</dd></div>)}
              </dl>
            </Panel>
          );
        })}
        <Notice>Press Ctrl K, or ⌘ K on a Mac, on any page to jump to a page, an agent or a run.</Notice>
      </div>
    </>
  );
}
