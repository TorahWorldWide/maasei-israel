"use client";

import { useState, useMemo, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import type { Entry } from "@/lib/data";
import type { CardEntry } from "@/lib/card";
import { entryCategories } from "@/lib/data";
import { useLang } from "@/components/LangProvider";
import { t, categoryLabel } from "@/lib/i18n";
import { eraOf, eraFromKey, erasPresent, eraDisplay } from "@/lib/era";
import { field, normalize, search as searchDocs } from "@/lib/searchText";
import EntryCard from "./EntryCard";

const CATEGORIES = ["הכל", "חסד", "המצאה מדעית", "תרומה לעולם", "היסטורי"] as const;
// short Latin names for the address bar
const KEY_BY_CAT: Record<string, string> = {
  חסד: "kindness",
  "המצאה מדעית": "science",
  "תרומה לעולם": "world",
  היסטורי: "history",
};
const CAT_BY_KEY: Record<string, string> = Object.fromEntries(
  Object.entries(KEY_BY_CAT).map(([cat, key]) => [key, cat]),
);

// 22.12: results already fetched in this visit, so Back from a deed page shows them
// at once and the page keeps its scroll position
const fetched = new Map<string, CardEntry[]>();

// 30.12: the list opens with the first deeds and grows by a button. How far this visitor opened
// it is kept for the visit, so Back from a deed page returns to the same place.
const STEP = 24;
let opened = { list: "", n: STEP };

// The search as the server runs it, on the catalog cards alone: only for when the
// server cannot be reached.
function searchCards(cards: CardEntry[], query: string): CardEntry[] {
  const docs = cards.map((c) => ({
    titles: [c.title, c.title_en ?? ""].map(normalize),
    fields: [field(100, [c.title, c.title_en], true), field(40, [c.description, c.description_en], true)],
  }));
  return searchDocs(docs, query).map((i) => cards[i]);
}

interface FeedProps {
  entries: CardEntry[];
  // From ?era=1800-1900,2000-2100 — parsed on the server so a shared link renders
  // already filtered instead of flashing the full catalog first.
  initialEras?: string[];
  initialCat?: string;
  initialQuery?: string;
  // the server's answer to initialQuery, over every deed on the site
  initialResults?: CardEntry[];
}

export default function Feed({ entries, initialEras = [], initialCat, initialQuery = "", initialResults }: FeedProps) {
  const { lang } = useLang();
  // 27.11: category, era and search live in the address (?cat=&era=&q=), so Back
  // from a deed page returns to the exact same filtered catalog. On the client the
  // current address wins (a Back navigation remounts this with the old props).
  const urlParams = () =>
    typeof window === "undefined" ? null : new URLSearchParams(window.location.search);
  const [category, setCategory] = useState<string>(() => {
    const key = urlParams()?.get("cat") ?? initialCat;
    return CAT_BY_KEY[key ?? ""] ?? "הכל";
  });
  const [eras, setEras] = useState<string[]>(() => {
    // a search reaches deeds from centuries the catalog alone does not have
    const searching = !!(urlParams()?.get("q") ?? initialQuery).trim();
    const valid = new Set(erasPresent(entries).map((e) => e.key));
    const fromUrl = urlParams()?.get("era")?.split(",").filter(Boolean);
    return (fromUrl ?? initialEras).filter((k) => valid.has(k) || (searching && eraFromKey(k)));
  });
  const [search, setSearch] = useState<string>(() => urlParams()?.get("q") ?? initialQuery);
  // 27.11: a card (photo included) opens the full deed page, never the old in-between modal
  const router = useRouter();

  // The list below the search box: the catalog, or the deeds the server found for the
  // query. While an answer is on its way the previous list stays in place.
  const query = search.trim();
  const [answer, setAnswer] = useState<{ query: string; results: CardEntry[] } | null>(() => {
    const q = search.trim();
    const results = fetched.get(q) ?? (q === initialQuery.trim() ? initialResults : undefined);
    return q && results ? { query: q, results } : null;
  });
  const type = (text: string) => {
    setSearch(text);
    if (!text.trim()) setAnswer(null); // back to the catalog
  };
  const waiting = !!query && answer?.query !== query;
  const pool = query && answer ? answer.results : entries;

  useEffect(() => {
    if (!waiting) return;
    const abort = new AbortController();
    const known = fetched.get(query);
    const timer = setTimeout(
      async () => {
        let results = known;
        if (!results) {
          try {
            const res = await fetch(`/api/search?q=${encodeURIComponent(query)}`, { signal: abort.signal });
            if (!res.ok) throw new Error(`search answered ${res.status}`);
            results = (await res.json()).results as CardEntry[];
            fetched.set(query, results);
          } catch (e) {
            if (abort.signal.aborted) return;
            console.error("[search]", e);
            results = searchCards(entries, query);
          }
        }
        if (!abort.signal.aborted) setAnswer({ query, results });
      },
      known ? 0 : 200,
    );
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [waiting, query, entries]);

  const allEras = useMemo(() => {
    const chosen = eras.map(eraFromKey).filter((e) => e !== null);
    const byKey = new Map([...erasPresent(entries), ...erasPresent(pool), ...chosen].map((e) => [e.key, e]));
    return [...byKey.values()].sort((a, b) => a.from - b.from);
  }, [entries, pool, eras]);

  const skipUrlWrite = useRef(true);

  useEffect(() => {
    if (skipUrlWrite.current) {
      skipUrlWrite.current = false;
      return;
    }
    const params = new URLSearchParams(window.location.search);
    if (eras.length) params.set("era", eras.join(","));
    else params.delete("era");
    const catKey = KEY_BY_CAT[category];
    if (catKey) params.set("cat", catKey);
    else params.delete("cat");
    if (search.trim()) params.set("q", search);
    else params.delete("q");
    const qs = params.toString();
    // keep Next's own history state, or Back/Forward lose their scroll position
    window.history.replaceState(window.history.state, "", (qs ? `?${qs}` : window.location.pathname) + window.location.hash);
  }, [eras, category, search]);

  const toggleEra = (key: string) =>
    setEras((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));

  // Everything except the era filter — the era counters are computed off this so
  // they stay truthful under an active category/search.
  const beforeEra = useMemo(() => {
    if (category === "הכל") return pool;
    return pool.filter((e) => entryCategories(e).includes(category as Entry["category"]));
  }, [pool, category]);

  const eraCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const e of beforeEra) {
      const era = eraOf(e.year);
      if (era) counts.set(era.key, (counts.get(era.key) ?? 0) + 1);
    }
    return counts;
  }, [beforeEra]);

  const filtered = useMemo(() => {
    if (!eras.length) return beforeEra;
    return beforeEra.filter((e) => eras.includes(eraOf(e.year)?.key ?? ""));
  }, [beforeEra, eras]);

  const list = `${category}|${eras.join(",")}|${query}`;
  const [shown, setShown] = useState(() => opened);
  const n = shown.list === list ? shown.n : STEP;
  const more = () => {
    opened = { list, n: n + STEP };
    setShown(opened);
  };

  return (
    <>
      {/* Controls */}
      <div className="flex flex-col gap-4 mb-8">
        {/* Search */}
        <div className="relative max-w-sm">
          <input
            type="search"
            placeholder={t(lang, "searchPlaceholder")}
            value={search}
            onChange={(e) => type(e.target.value)}
            className="w-full pr-10 pl-4 py-2.5 rounded-full border border-[rgba(201,168,74,0.25)] bg-[#0f234d]/70 text-sm text-white placeholder:text-blue-200/40 focus:outline-none focus:ring-2 focus:ring-[#c9a84a]/40 focus:border-[#c9a84a]/60 transition-shadow"
            aria-label={t(lang, "searchAria")}
          />
          <svg
            className="absolute right-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-blue-200/40 pointer-events-none"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M21 21l-4.35-4.35M17 11A6 6 0 115 11a6 6 0 0112 0z"
            />
          </svg>
        </div>

        {/* Category chips */}
        <div className="flex flex-wrap gap-2" role="group" aria-label={t(lang, "filterByCategory")}>
          {CATEGORIES.map((cat) => (
            <button
              key={cat}
              onClick={() => setCategory(cat)}
              className={`px-4 py-1.5 rounded-full text-sm font-medium border transition-all duration-150 ${
                category === cat
                  ? "bg-gradient-to-b from-[#e6c66e] to-[#c9a84a] text-[#0a1834] border-[#c9a84a] shadow-sm"
                  : "bg-[#0f234d]/60 text-blue-100/80 border-[rgba(201,168,74,0.2)] hover:border-[#c9a84a]/50 hover:text-white"
              }`}
              aria-pressed={category === cat}
            >
              {categoryLabel(lang, cat)}
            </button>
          ))}
        </div>

        {/* Era chips — multi-select, union across the chosen centuries */}
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t(lang, "filterByEra")}>
          {allEras.map((era) => {
            const on = eras.includes(era.key);
            return (
              <button
                key={era.key}
                onClick={() => toggleEra(era.key)}
                className={`px-3 py-1 rounded-full text-xs font-medium border transition-all duration-150 ${
                  on
                    ? "bg-sky-500/90 text-white border-sky-400"
                    : "bg-[#0f234d]/50 text-blue-200/60 border-[rgba(201,168,74,0.15)] hover:border-sky-400/50 hover:text-sky-200"
                }`}
                aria-pressed={on}
              >
                <span dir="ltr">{eraDisplay(era, lang)}</span>
                <span className={`ms-1.5 ${on ? "text-white/70" : "text-blue-200/40"}`}>
                  · {eraCounts.get(era.key) ?? 0}
                </span>
              </button>
            );
          })}
          {eras.length > 0 && (
            <button
              onClick={() => setEras([])}
              className="text-xs text-[#e6c66e] hover:text-[#f0d585] underline underline-offset-2"
            >
              {t(lang, "clearFilter")}
            </button>
          )}
        </div>
      </div>

      {/* Results count */}
      {query && (
        <p className="text-sm text-[#5a4a3a] mb-5" role="status">
          {waiting ? (
            t(lang, "searching")
          ) : (
            <>
              {filtered.length} {t(lang, "resultsWord")} &ldquo;<bdi>{query}</bdi>&rdquo;
            </>
          )}
        </p>
      )}

      {/* Grid */}
      {filtered.length === 0 && !waiting ? (
        <div className="text-center py-20 text-[#5a4a3a]">
          <p className="text-lg">{t(lang, "noItems")}</p>
          <button
            onClick={() => {
              setCategory("הכל");
              setEras([]);
              type("");
            }}
            className="mt-3 text-[#6b4426] hover:text-[#1f1a14] text-sm underline"
          >
            {t(lang, "clearFilter")}
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
          {filtered.slice(0, n).map((entry) => (
            <EntryCard
              key={entry.id}
              entry={entry}
              onClick={() => router.push(entry.href ?? `/deed/${entry.id}`)}
              onEraClick={(key) => setEras([key])}
            />
          ))}
        </div>
      )}
      {filtered.length > n && (
        <div className="mt-10 text-center">
          <button
            onClick={more}
            className="px-6 py-2.5 rounded-full text-sm font-semibold bg-[#6b4426] text-[#f6f0e2] hover:bg-[#8a5a34] transition-colors"
          >
            {lang === "en" ? `More deeds (${filtered.length - n})` : `עוד מעשים (${filtered.length - n})`}
          </button>
        </div>
      )}
    </>
  );
}
