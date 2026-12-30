// 30.12: the one place that says which museum deeds are on the site and what each part of the
// site shows of them. Pure functions: scripts/deeds-index.mjs runs them before every build
// (Node reads this file as it is, so only type imports may use "@/"), and ready.ts at runtime.
import type { Category } from "@/lib/data";
import type { CardEntry } from "@/lib/card";
import type { MuseumMedia, MuseumPageData } from "@/lib/museum";

export type Bar = {
  museum_min_confirmed: number;
  museum_needs_english: boolean;
  museum_min_images: number;
  museum_max_videos: number;
  museum_approved_below_bar: Record<string, string>;
  museum_held: Record<string, string>;
};
export type Leads = {
  /** pages written before the leads list and the picture rule (14.12, 17.12) */
  old: Set<string>;
  /** lead id → the page it was handed out for */
  slugOf: Map<string, string>;
};

export function readLeads(
  leads: { leads: { id: string; status: string; slug?: string }[] },
  grandfathered: { slugs: string[] },
): Leads {
  return {
    old: new Set(grandfathered.slugs),
    slugOf: new Map(
      leads.leads
        .filter((l) => (l.status === "in-research" || l.status === "researched") && l.slug)
        .map((l) => [l.id, l.slug as string]),
    ),
  };
}

const count = (page: MuseumPageData, kind: MuseumMedia["kind"]) => (page.media ?? []).filter((m) => m.kind === kind).length;

/** Every reason a deed is not on the public site. An empty list: it is on, everywhere. */
export function whyNotReady(page: MuseumPageData, hasEnglish: boolean, bar: Bar, leads: Leads): string[] {
  const why: string[] = [];
  const slug = String(page.slug ?? "");
  const old = leads.old.has(slug);
  if (slug in bar.museum_held) why.push(`held: ${bar.museum_held[slug]}`);
  if (!old && leads.slugOf.get(String(page.meta?.lead_id ?? "")) !== slug) why.push("no lead in data/leads/leads.json is bound to it");
  if (String(page.check?.passed) !== "true") why.push("its check has not passed");
  const confirmed = Number(page.check?.counts?.confirmed ?? 0);
  if (confirmed < bar.museum_min_confirmed && !(slug in bar.museum_approved_below_bar)) {
    why.push(`${confirmed} confirmed sentences, ${bar.museum_min_confirmed} are needed`);
  }
  if (bar.museum_needs_english && !hasEnglish) why.push("no English page");
  if (!old) {
    const images = count(page, "image");
    const videos = count(page, "video");
    if (images < bar.museum_min_images) why.push(`${images} pictures, ${bar.museum_min_images} are needed`);
    if (!videos && !page.no_video) why.push("no video, and no no_video note saying that none exists");
    if (videos > bar.museum_max_videos) why.push(`${videos} videos, at most ${bar.museum_max_videos}`);
  }
  return why;
}

// The museum files carry a story type; the category chips go by this.
export const CATEGORIES_BY_TYPE: Record<string, Category[]> = {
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

/**
 * The number the years filter goes by, read from the year as the page writes it:
 * "1943–1944" → 1943, "The 1970s" → 1970, "Around 700 BCE" → -700, "3rd century" → 201.
 */
export function yearNumber(...texts: (string | number | null | undefined)[]): number | null {
  for (const raw of texts) {
    const text = String(raw ?? "");
    const before = /\bBCE?\b|לפנה|לפני הספירה/.test(text) ? -1 : 1;
    const century = text.match(/(\d{1,2})(?:st|nd|rd|th) century/i);
    const decade = text.match(/שנות ה-?(\d0)(?!\d)/);
    const plain = text.match(/\d{3,4}/) ?? text.match(/\d{1,2}(?!\d)/);
    if (century) return before * ((Number(century[1]) - 1) * 100 + 1);
    if (decade) return 1900 + Number(decade[1]);
    if (/last century BCE/i.test(text)) return -1;
    if (plain) return before * Number(plain[0]);
  }
  return null;
}

const lines = (p?: { text: string }[]) => (p ?? []).map((s) => s.text);
const latin = (names: (string | undefined)[]) => names.find((x) => x && !/[֐-׿]/.test(x));

/** The deed as the theater, the list, the filters and the search show it. */
export function museumCard(he: MuseumPageData, en: MuseumPageData | undefined): CardEntry {
  const byId = new Map(he.media.map((m) => [m.id, m]));
  const hero = (he.hero_media ?? []).map((id) => byId.get(id));
  // the video chosen to open the page, else the page's first; with no video, its best picture
  const video = [...hero, ...he.media].find((m) => m?.kind === "video" && m.youtube_id);
  const shot = video ? undefined : [...hero, ...he.media].find((m) => m?.kind === "image");
  const shotEn = shot && en?.media.find((m) => m.id === shot.id);
  const categories = CATEGORIES_BY_TYPE[he.canonical_type ?? ""] ?? [];
  const plainYear = /^\d{1,4}$/.test(String(he.year ?? ""));
  return {
    id: `museum-${he.slug}`,
    href: `/museum/${he.slug}`,
    title: he.deed ?? he.title,
    // the English file keeps the Hebrew name in "deed"; its English name is "title"
    title_en: latin([en?.title, en?.deed]),
    description: lines(he.trailer).slice(0, 2).join(" "),
    description_en: lines(en?.trailer).slice(0, 2).join(" ") || undefined,
    category: categories[0],
    categories,
    year: yearNumber(en?.year, he.year),
    year_text: plainYear ? undefined : String(he.year ?? "") || undefined,
    year_text_en: plainYear ? undefined : String(en?.year ?? "") || undefined,
    media_type: video ? "video_embed" : "image",
    media_url: video ? `https://www.youtube.com/watch?v=${video.youtube_id}` : (shot?.url ?? ""),
    photo_caption: shot?.caption,
    photo_caption_en: shotEn?.caption,
    photo_credit: shot ? [shot.credit, shot.licence].filter(Boolean).join(" · ") : undefined,
    source_url: "",
    source_label: "",
    source_count: he.sources.length,
  };
}

/** What the search reads of a deed, strongest first; the full story only when nothing else matches. */
export type SearchText = { titles: string[]; lead: string[]; facts: string[]; story: string[] };

function story(page: MuseumPageData): string[] {
  return [
    ...page.stations.flatMap((s) => [s.title, ...s.paragraphs.flatMap(lines)]),
    ...lines(page.unknowns),
    ...(page.disagreements ?? []).flatMap((d) => [d.question, ...d.versions.map((v) => v.says)]),
  ];
}

export function museumSearchText(he: MuseumPageData, en: MuseumPageData | undefined): SearchText {
  return {
    titles: [he.deed, he.title, en?.title, en?.deed].filter((t): t is string => !!t),
    lead: [...lines(he.trailer), ...lines(en?.trailer)],
    facts: [
      ...[...(he.glance ?? []), ...(en?.glance ?? [])].map((g) => g.value),
      String(he.year ?? ""),
      String(he.slug).replace(/-/g, " "),
    ],
    story: [...story(he), ...(en ? story(en) : [])],
  };
}
