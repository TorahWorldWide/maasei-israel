import fs from "node:fs/promises";
import path from "node:path";
import type { Entry } from "@/lib/data";
import { getApprovedEntries } from "@/lib/data";
import type { CardEntry } from "@/lib/card";
import { toCardEntry } from "@/lib/card";
import { normalize } from "@/lib/searchText";

/**
 * 30.12: every deed on the public site, once. The theater, the list with its categories and
 * years, the search and all the counts read this one list, so a new deed shows up in all of
 * them by itself. It holds the museum deeds, written by scripts/deeds-index.mjs before each
 * build, and the deeds of the older catalog (Supabase) that have no museum page.
 */
type MuseumDeed = { slug: string; videos: number; catalog_ids?: string[]; card: CardEntry };
export type Deed = { slug: string; card: CardEntry; videos: number; older?: Entry };

export async function readGenerated<T>(file: string): Promise<T> {
  return JSON.parse(await fs.readFile(path.join(process.cwd(), "data", "generated", file), "utf8")) as T;
}

/** Museum deeds plus catalog deeds; a deed that is in both is shown once, by its museum page. */
export function mergeDeeds(museum: MuseumDeed[], catalog: Entry[]): Deed[] {
  const bySlug = new Map<string, Deed>(museum.map((d) => [d.slug, { slug: d.slug, card: d.card, videos: d.videos }]));
  const byCatalogId = new Map(museum.flatMap((d) => (d.catalog_ids ?? []).map((id) => [id, d.slug])));
  const byTitle = new Map(museum.map((d) => [normalize(d.card.title), d.slug]));
  const extra: Deed[] = [];
  for (const e of catalog) {
    const slug = byCatalogId.get(e.id) ?? byTitle.get(normalize(e.title)) ?? "";
    const twin = bySlug.get(slug);
    const old = toCardEntry(e);
    if (!twin) {
      extra.push({ slug: "", card: old, videos: e.media_type === "image" ? 0 : 1, older: e });
      continue;
    }
    // it keeps the categories that were chosen for it by hand in the catalog
    const categories = old.categories?.length ? old.categories : [old.category];
    bySlug.set(slug, { ...twin, card: { ...twin.card, category: categories[0], categories }, older: e });
  }
  return [...bySlug.values(), ...extra];
}

// The museum list changes only with a deployment, so a server reads it once. The catalog is a
// database read of about 2 MB: at most every ten minutes, and when it fails the site still
// shows the museum deeds and asks again on the next visit.
const CATALOG_TTL = 10 * 60 * 1000;
let museumOnce: Promise<MuseumDeed[]> | undefined;
let merged: { at: number; deeds: Promise<Deed[]> } | undefined;

export async function allDeeds(): Promise<Deed[]> {
  museumOnce ??= readGenerated<MuseumDeed[]>("deeds.json").catch((e) => {
    museumOnce = undefined;
    throw e;
  });
  if (!merged || Date.now() - merged.at > CATALOG_TTL) {
    const museum = museumOnce;
    const deeds = (async () => {
      const [pages, catalog] = await Promise.all([
        museum,
        getApprovedEntries().catch((e): Entry[] => {
          console.error("[deeds] catalog unavailable:", e);
          merged = undefined;
          return [];
        }),
      ]);
      return mergeDeeds(pages, catalog);
    })();
    merged = { at: Date.now(), deeds };
    deeds.catch(() => { merged = undefined; });
  }
  return merged.deeds;
}

export type DeedNumbers = { deeds: number; sources: number; videos: number };

export function numbersOf(deeds: Deed[]): DeedNumbers {
  return {
    deeds: deeds.length,
    sources: deeds.reduce((n, d) => n + (d.card.source_count ?? d.card.citations?.length ?? 0), 0),
    videos: deeds.reduce((n, d) => n + d.videos, 0),
  };
}
