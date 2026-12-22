// 22.12: the site search. Pure text matching (no files, no database), shared by the
// server search (src/lib/search.ts) and the catalog's offline fallback (Feed.tsx).

const FINAL_LETTERS: Record<string, string> = { "ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ" };
const PREFIX_LETTERS = "והבלמשכ";
// words too common to search by; ignored when the query has any other word
const SMALL_WORDS = new Set(
  "a an and at by for from in of on or the to with של את על עמ או גמ".split(" "),
);

/** One spelling for every way of typing a word: case, accents, niqqud, quote marks, final letters. */
export function normalize(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "") // accents and niqqud: é → e, שָׁלוֹם → שלום
    .toLowerCase()
    .replace(/(?<![\p{L}\p{N}])(?:\p{L}\.){2,}\p{L}?(?![\p{L}\p{N}])/gu, (m) => m.replace(/\./g, "")) // s.a.c.h. → sach
    .replace(/["'`´‘’‚‛“”„‟′″ʹʻʼʾʿ׳״]/g, "") // child's → childs, צה"ל → צהל
    .replace(/(\d)[,٬](?=\d{3})/g, "$1") // 14,325 → 14325
    .replace(/ı/g, "i")
    .replace(/[ךםןףץ]/g, (c) => FINAL_LETTERS[c])
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

/** The words of a text, plus the joined form of hyphenated ones (bar-natan → bar, natan, barnatan). */
export function words(text: string): string[] {
  const joined = (text.match(/[\p{L}\p{M}\p{N}'’"״׳]+(?:[-־‐‑–][\p{L}\p{M}\p{N}'’"״׳]+)+/gu) ?? [])
    .map((w) => normalize(w.replace(/[-־‐‑–]/g, "")))
    .filter((w) => !w.includes(" "));
  return [...normalize(text).split(" ").filter(Boolean), ...joined];
}

/**
 * Initials of the names in an English text: "Save a Child's Heart" → sach and sch.
 * A name is a run of capitalised words, with small words (a, of, the…) allowed inside it.
 */
export function initials(text: string): string[] {
  const out = new Set<string>();
  const name = /(?<![\p{L}\p{N}])\p{Lu}[\p{L}\p{M}'’]*(?:[ -](?:(?:a|an|and|de|for|in|of|on|the|to) )*\p{Lu}[\p{L}\p{M}'’]*)+/gu;
  for (const [run] of text.matchAll(name)) {
    const parts = run.split(/[ -]/).filter(Boolean);
    if (/^(The|A|An|In|At|On|By)$/.test(parts[0])) parts.shift();
    const all = normalize(parts.map((p) => p[0]).join(""));
    const big = normalize(parts.filter((p) => /^\p{Lu}/u.test(p)).map((p) => p[0]).join(""));
    for (const s of [all, big]) if (s.length >= 3 && s.length <= 8) out.add(s);
  }
  return [...out];
}

/** A deed's searchable fields, from the most telling (its titles) to the least. */
export type SearchField = { words: Set<string>; initials?: Set<string>; weight: number };
export type SearchDoc = { fields: SearchField[]; titles: string[] };

export function field(weight: number, texts: (string | null | undefined)[], withInitials = false): SearchField {
  const present = texts.filter((t): t is string => !!t);
  return {
    weight,
    words: new Set(present.flatMap(words)),
    initials: withInitials ? new Set(present.flatMap(initials)) : undefined,
  };
}

const hebrew = (w: string) => /^[א-ת]/.test(w);

// a Hebrew word without its leading ו/ה/ב/ל/מ/ש/כ letters: ולהלב → להלב, הלב, לב
function withoutPrefixes(w: string, max: number, minLeft: number): string[] {
  const out: string[] = [];
  let rest = w;
  for (let i = 0; i < max && rest.length - 1 >= minLeft && PREFIX_LETTERS.includes(rest[0]); i++) {
    rest = rest.slice(1);
    out.push(rest);
  }
  return out;
}

type Test = (word: string) => number; // 0 = no match, up to 1 = the very word

// How a typed word may match, strictest first. A looser step is used only when no
// deed at all matches the stricter one, so "לב" finds hearts and not "לבן".
function steps(q: string): Test[] {
  const whole: Test = (w) =>
    w === q ? 1 : hebrew(w) && withoutPrefixes(w, 3, 2).includes(q) ? 0.95 : 0;
  const start: Test = (w) =>
    whole(w) ||
    (w.startsWith(q) || (hebrew(w) && withoutPrefixes(w, 2, 3).some((v) => v.startsWith(q))) ? 0.6 : 0) ||
    (q.length >= 4 && q.endsWith("s") && w === q.slice(0, -1) ? 0.6 : 0);
  if (q.length <= 2) return [whole, start];
  const stripped = hebrew(q) ? withoutPrefixes(q, 2, 2) : [];
  const bare: Test = (w) =>
    stripped.includes(w) || (hebrew(w) && withoutPrefixes(w, 3, 2).some((v) => stripped.includes(v))) ? 0.5 : 0;
  const inside: Test = (w) => (w.includes(q) ? 0.3 : 0);
  return stripped.length ? [start, bare, inside] : [start, inside];
}

function score(doc: SearchDoc, q: string, test: Test): number {
  let best = 0;
  for (const f of doc.fields) {
    if (best >= f.weight) continue;
    if (f.initials?.has(q)) best = Math.max(best, f.weight);
    for (const w of f.words) {
      const hit = test(w);
      if (hit) best = Math.max(best, hit * f.weight);
      if (hit === 1) break;
    }
  }
  return best;
}

/**
 * The indexes of the deeds that hold every word of the query, in any order, best first.
 * An empty list means no deed holds them all.
 */
export function search(docs: SearchDoc[], query: string): number[] {
  let tokens = [...new Set(normalize(query).split(" ").filter(Boolean))];
  const telling = tokens.filter((t) => !SMALL_WORDS.has(t) && t.length > 1);
  if (telling.length) tokens = telling;
  if (!tokens.length) return [];

  const totals = new Map<number, number>(docs.map((_, i) => [i, 0]));
  for (const q of tokens) {
    let hits = new Map<number, number>();
    for (const test of steps(q)) {
      hits = new Map(docs.flatMap((d, i) => { const s = score(d, q, test); return s ? [[i, s] as const] : []; }));
      if (hits.size) break;
    }
    for (const [i, sum] of totals) {
      const s = hits.get(i);
      if (s) totals.set(i, sum + s);
      else totals.delete(i);
    }
    if (!totals.size) return [];
  }
  // first the deeds whose title holds the words as typed, and among equals the ones it opens with
  const phrase = normalize(query);
  for (const [i, sum] of totals) {
    const together = tokens.length > 1 && docs[i].titles.some((t) => t.includes(phrase)) ? 100 : 0;
    totals.set(i, sum + together + (docs[i].titles.some((t) => t.startsWith(phrase)) ? 10 : 0));
  }
  return [...totals].sort((a, b) => b[1] - a[1] || a[0] - b[0]).map(([i]) => i);
}
