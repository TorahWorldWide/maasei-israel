import bar from "@/data/ready-bar.json";
import type { Entry } from "@/lib/data";

/**
 * 27.11: "only finished, full pages on the public site" (Tomer). One measurable
 * bar, in src/data/ready-bar.json, shared with scripts/not_ready_report.py:
 *  - an old-catalog deed needs at least `catalog_min_sentences` sentences of text
 *    on its page (Entebbe had 6: mostly photos);
 *  - a museum page needs a passed check with at least `museum_min_confirmed`
 *    confirmed sentences, and its English translation.
 * A deed below the bar is not deleted: it is left out of the catalog and the reel,
 * and its page answers 404 unless opened with ?draft=1.
 */
export const READY_BAR = bar;

// A sentence ends in . ! or ? and has at least 15 characters (so "ד"ר." or a lone number is not one).
export function countSentences(text?: string | null): number {
  if (!text) return 0;
  return text.split(/(?<=[.!?])\s+/).filter((s) => s.trim().length >= 15).length;
}

export function entrySentences(e: Entry): number {
  const parts = [e.description, e.origin_story, e.act, e.ripple, e.aftermath, e.recognition, ...(e.sections ?? []).map((s) => s.body)];
  return parts.reduce((n, p) => n + countSentences(p), 0);
}

export function isReadyEntry(e: Entry): boolean {
  return entrySentences(e) >= bar.catalog_min_sentences;
}

type MuseumCheck = { slug?: unknown; check?: { passed?: unknown; counts?: { confirmed?: unknown } } };

// pages Tomer approved by name although they are below the bar (10.12: Karchi, 35 sentences)
const APPROVED: Record<string, string> = (bar as { museum_approved_below_bar?: Record<string, string> }).museum_approved_below_bar ?? {};

// 15.12: pages Tomer held back from the public site until a source settles they belong
// (e.g. no source yet for a Jewish parent). Each note says what would bring it back.
const HELD: Record<string, string> = (bar as { museum_held?: Record<string, string> }).museum_held ?? {};

export function isReadyMuseum(he: MuseumCheck, hasEnglish: boolean): boolean {
  if (String(he.slug ?? "") in HELD) return false;
  const confirmed = Number(he.check?.counts?.confirmed ?? 0);
  return String(he.check?.passed) === "true" || he.check?.passed === true
    ? (confirmed >= bar.museum_min_confirmed || String(he.slug ?? "") in APPROVED) && (hasEnglish || !bar.museum_needs_english)
    : false;
}
