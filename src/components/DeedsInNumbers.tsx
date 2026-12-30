"use client";

import { useMemo } from "react";
import type { CardEntry } from "@/lib/card";
import { entryCategories } from "@/lib/data";
import type { DeedNumbers } from "@/lib/deeds";
import { useLang } from "@/components/LangProvider";
import { t, categoryLabel } from "@/lib/i18n";

/** 30.12: the big picture in numbers, all counted from the deeds themselves on every visit. */
export default function DeedsInNumbers({ entries, numbers }: { entries: CardEntry[]; numbers: DeedNumbers }) {
  const { lang } = useLang();
  const en = lang === "en";
  const categories = useMemo(() => {
    const counts = new Map<string, number>();
    for (const e of entries) for (const c of entryCategories(e)) counts.set(c, (counts.get(c) ?? 0) + 1);
    return [...counts].sort((a, b) => b[1] - a[1]);
  }, [entries]);
  const stats: [string, number][] = [
    [en ? "deeds" : "מעשים", numbers.deeds],
    [en ? "sources" : "מקורות", numbers.sources],
    [en ? "videos" : "סרטונים", numbers.videos],
    ...categories.map(([c, n]): [string, number] => [categoryLabel(lang, c), n]),
  ];
  return (
    <section className="relative w-full" style={{ background: "linear-gradient(to bottom, #0a1834, #081026)" }} aria-labelledby="numbers-h">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 py-14 text-center">
        <div className="gold-rule max-w-[140px] mx-auto mb-5" />
        <h2 id="numbers-h" className="text-2xl md:text-4xl font-extrabold leading-tight text-white" style={{ fontFamily: "var(--font-frank-ruhl), serif" }}>
          {t(lang, "overviewKicker")}
        </h2>
        <div className="mt-8 flex flex-wrap justify-center gap-4 md:gap-8">
          {stats.map(([label, n]) => (
            <div key={label} className="flex flex-col items-center min-w-[5.5rem]">
              <span className="text-2xl md:text-3xl font-extrabold" style={{ color: "#e6c66e" }}>
                {n.toLocaleString(en ? "en-US" : "he-IL")}
              </span>
              <span className="text-[11px] md:text-xs text-blue-200/60 mt-1">{label}</span>
            </div>
          ))}
        </div>
        <div className="gold-rule max-w-[140px] mx-auto mt-8" />
      </div>
    </section>
  );
}
