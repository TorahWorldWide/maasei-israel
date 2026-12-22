import fs from "node:fs/promises";
import path from "node:path";
import type { Category, Entry } from "@/lib/data";
import { getApprovedEntries } from "@/lib/data";
import twinsFile from "@/data/catalog-twins.json";
import type { CardEntry } from "@/lib/card";
import { toCardEntry } from "@/lib/card";
import type { MuseumPageData } from "@/lib/museum";
import { isReadyMuseum } from "@/lib/ready";
import { field, normalize, search, type SearchDoc } from "@/lib/searchText";
import { ytId } from "@/lib/youtube";

/**
 * 22.12: the search covers every public deed once: all finished museum pages
 * (data/museum/*.json, the same bar as the page itself) and the older catalog
 * deeds that have no museum page. It runs here on the server, so the browser
 * receives only the cards that match.
 */
const DIR = path.join(process.cwd(), "data", "museum");
const TWINS: Record<string, string> = twinsFile.twins;

// The museum files carry a story type and no catalog category. This is what the
// category chips go by when a search is narrowed; a deed that is also in the
// catalog keeps its catalog category.
const CATEGORIES_BY_TYPE: Record<string, Category[]> = {
  "ongoing-charity": ["חסד"],
  "rescue-operation": ["חסד", "היסטורי"],
  "scientific-discovery": ["המצאה מדעית"],
  "single-inventor": ["המצאה מדעית"],
  "team-invention": ["המצאה מדעית"],
  "person-invention": ["המצאה מדעית"],
  "idea-that-changed": ["תרומה לעולם"],
  "cultural-creation": ["תרומה לעולם"],
  "historical-figure": ["היסטורי"],
  "individual-heroism": ["היסטורי"],
};

type Deed = { slug: string; card: CardEntry; doc: SearchDoc; story: () => SearchDoc };

// the full stories are split into words only when a search first needs them
function once<T>(make: () => T): () => T {
  let made: { value: T } | undefined;
  return () => (made ??= { value: make() }).value;
}

async function readJson<T>(file: string): Promise<T | undefined> {
  try {
    return JSON.parse(await fs.readFile(path.join(DIR, file), "utf8")) as T;
  } catch {
    return undefined;
  }
}

const lines = (p?: { text: string }[]) => (p ?? []).map((s) => s.text);

function story(page: MuseumPageData): string[] {
  return [
    ...page.stations.flatMap((s) => [s.title, ...s.paragraphs.flatMap(lines)]),
    ...lines(page.unknowns),
    ...(page.disagreements ?? []).flatMap((d) => [d.question, ...d.versions.map((v) => v.says)]),
  ];
}

async function readMuseumDeeds(): Promise<Deed[]> {
  const reel = (await readJson<{ reel: { slug: string; video?: string; image?: string }[] }>("reel.json"))?.reel ?? [];
  const media = new Map(reel.map((r) => [r.slug, r]));
  const slugs = (await fs.readdir(DIR))
    .filter((f) => /^[a-z0-9][a-z0-9-]*\.json$/.test(f) && f !== "reel.json")
    .map((f) => f.slice(0, -".json".length))
    .sort();
  const deeds = await Promise.all(
    slugs.map(async (slug): Promise<Deed | null> => {
      const [he, en] = await Promise.all([readJson<MuseumPageData>(`${slug}.json`), readJson<MuseumPageData>(`${slug}.en.json`)]);
      if (!he || he.schema !== "maasei-museum/1" || !isReadyMuseum(he, !!en)) return null;
      const video = ytId(media.get(slug)?.video);
      const image = video
        ? `https://i.ytimg.com/vi/${video}/hqdefault.jpg`
        : (media.get(slug)?.image ?? he.media.find((m) => m.kind === "image")?.url ?? "");
      const year = String(he.year ?? ""); // a few files hold it as a number
      const yearNum = parseInt(year, 10);
      const categories = CATEGORIES_BY_TYPE[he.canonical_type ?? ""] ?? ["תרומה לעולם"];
      const titles = [he.deed, he.title, en?.title, en?.deed];
      const lead = [...lines(he.trailer), ...lines(en?.trailer)];
      const facts = [...(he.glance ?? []), ...(en?.glance ?? [])].map((g) => g.value);
      const text = [...titles, ...lead, ...facts, ...story(he), ...(en ? story(en) : [])];
      return {
        slug,
        card: {
          id: `museum-${slug}`,
          href: `/museum/${slug}`,
          title: he.deed,
          // the English file keeps the Hebrew name in "deed"; its English name is "title"
          title_en: [en?.title, en?.deed].find((x) => x && !/[֐-׿]/.test(x)),
          description: lines(he.trailer).slice(0, 2).join(" "),
          description_en: lines(en?.trailer).slice(0, 2).join(" ") || undefined,
          category: categories[0],
          categories,
          year: Number.isFinite(yearNum) ? yearNum : null,
          media_type: "image",
          media_url: image,
          source_url: "",
          source_label: "",
          source_count: he.sources.length,
        },
        doc: {
          titles: titles.filter((t): t is string => !!t).map(normalize),
          fields: [field(100, titles, true), field(40, lead, true), field(30, [...facts, year, slug.replace(/-/g, " ")], true)],
        },
        story: once(() => ({ titles: [], fields: [field(10, text, true)] })),
      };
    }),
  );
  return deeds.filter((d): d is Deed => !!d);
}

function catalogDeed(e: Entry): Deed {
  return {
    slug: "",
    card: toCardEntry(e),
    doc: {
      titles: [e.title, e.title_en].filter((t): t is string => !!t).map(normalize),
      fields: [field(100, [e.title, e.title_en], true), field(40, [e.description, e.description_en], true)],
    },
    story: once(() => ({
      titles: [],
      fields: [
        field(10, [
          e.title, e.title_en, e.description, e.description_en, e.origin_story, e.origin_story_en, e.act, e.act_en,
          e.ripple, e.ripple_en, e.aftermath, e.aftermath_en, e.recognition, e.recognition_en,
          ...(e.sections ?? []).filter((s) => s.kind !== "sources").flatMap((s) => [s.heading, s.heading_en, s.body, s.body_en]),
        ], true),
      ],
    })),
  };
}

/** Museum deeds plus catalog deeds, a deed that is in both shown once (its museum page). */
export function mergeDeeds(museum: Deed[], catalog: Entry[]): Deed[] {
  const bySlug = new Map(museum.map((d) => [d.slug, d]));
  const byTitle = new Map(museum.map((d) => [normalize(d.card.title), d.slug]));
  const extra: Deed[] = [];
  for (const e of catalog) {
    const slug = TWINS[e.id] ?? byTitle.get(normalize(e.title)) ?? "";
    const twin = bySlug.get(slug);
    if (!twin) {
      extra.push(catalogDeed(e));
      continue;
    }
    const old = catalogDeed(e);
    const categories = old.card.categories?.length ? old.card.categories : [old.card.category];
    // what the older card says still finds the deed
    bySlug.set(slug, {
      ...twin,
      card: { ...twin.card, category: categories[0], categories },
      doc: { titles: [...twin.doc.titles, ...old.doc.titles], fields: [...twin.doc.fields, ...old.doc.fields] },
    });
  }
  return [...bySlug.values(), ...extra];
}

// The museum files change only with a deployment, so they are read once per server.
// The catalog is a database read of about 2 MB, so a server repeats it every ten
// minutes at most, and a failed read costs the search only the catalog-only deeds.
const CATALOG_TTL = 10 * 60 * 1000;
let museumOnce: Promise<Deed[]> | undefined;
let merged: { at: number; deeds: Promise<Deed[]> } | undefined;

async function allDeeds(): Promise<Deed[]> {
  museumOnce ??= readMuseumDeeds().catch((e) => {
    museumOnce = undefined;
    throw e;
  });
  if (!merged || Date.now() - merged.at > CATALOG_TTL) {
    const museum = museumOnce;
    const deeds = (async () => {
      const [pages, catalog] = await Promise.all([
        museum,
        getApprovedEntries().catch((e): Entry[] => {
          console.error("[search] catalog unavailable:", e);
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

export const MAX_QUERY = 200;

/** Every public deed that matches, best first. The full stories are searched only when no title, opening or key fact matches. */
export async function searchDeeds(query: string): Promise<CardEntry[]> {
  const q = query.trim().slice(0, MAX_QUERY);
  if (!q) return [];
  const deeds = await allDeeds();
  const strong = search(deeds.map((d) => d.doc), q);
  const found = strong.length ? strong : search(deeds.map((d) => d.story()), q);
  return found.map((i) => deeds[i].card);
}
