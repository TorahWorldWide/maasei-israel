"use client";

import { useEffect, useState } from "react";

// 9.12 DIRECTIONS (temporary): a floating bar to flip between the ten border designs.
// Shown only when the address has ?look=… ; the real page never shows it.
const LOOKS = [
  { n: 0, he: "המצב היום" },
  { n: 1, he: "חיתוך נקי" },
  { n: 2, he: "קו של אור" },
  { n: 3, he: "וילון" },
  { n: 4, he: "שפת במה" },
  { n: 5, he: "הדף עולה" },
  { n: 6, he: "שחר" },
  { n: 7, he: "קרן מקרן" },
  { n: 8, he: "סרט צילום" },
  { n: 9, he: "נייר קרוע" },
  { n: 10, he: "החדר מואר" },
  { n: 11, he: "קלעים + במה" },
  { n: 12, he: "וילון יורד לבמה" },
  { n: 13, he: "★ במה מלאה" },
];

export default function LookSwitcher() {
  const [look, setLook] = useState<number | null>(null);
  useEffect(() => {
    const v = new URLSearchParams(window.location.search).get("look");
    if (v !== null) setLook(Number(v) || 0); // eslint-disable-line react-hooks/set-state-in-effect
  }, []);
  if (look === null) return null;
  return (
    <nav className="look-switcher" dir="rtl" aria-label="בחירת עיצוב">
      {LOOKS.map((l) => (
        <a key={l.n} href={`/?look=${l.n}`} className={l.n === look ? "on" : undefined}>
          <b>{l.n || "·"}</b> {l.he}
        </a>
      ))}
    </nav>
  );
}
