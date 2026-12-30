import type { CardEntry } from "@/lib/card";
import { allDeeds, readGenerated, type Deed } from "@/lib/deeds";
import type { SearchText } from "@/lib/deedRules";
import { field, normalize, search, type SearchDoc } from "@/lib/searchText";

/**
 * 22.12: the search covers every public deed once (src/lib/deeds.ts). It runs here on the
 * server, so the browser receives only the cards that match.
 */
type Searchable = { card: CardEntry; doc: SearchDoc; story: () => SearchDoc };

// the full stories are split into words only when a search first needs them
function once<T>(make: () => T): () => T {
  let made: { value: T } | undefined;
  return () => (made ??= { value: make() }).value;
}

function searchable({ slug, card, older: e }: Deed, texts: Record<string, SearchText>): Searchable {
  const t = texts[slug];
  // what the older catalog says of a deed finds it too
  const titles = [...(t?.titles ?? []), e?.title, e?.title_en].filter((x): x is string => !!x);
  const oldLead = [e?.description, e?.description_en];
  const oldStory = e && !t
    ? [
        e.origin_story, e.origin_story_en, e.act, e.act_en, e.ripple, e.ripple_en, e.aftermath, e.aftermath_en, e.recognition, e.recognition_en,
        ...(e.sections ?? []).filter((s) => s.kind !== "sources").flatMap((s) => [s.heading, s.heading_en, s.body, s.body_en]),
      ]
    : [];
  return {
    card,
    doc: {
      titles: titles.map(normalize),
      fields: [field(100, titles, true), field(40, [...(t?.lead ?? []), ...oldLead], true), field(30, t?.facts ?? [], true)],
    },
    story: once(() => ({
      titles: [],
      fields: [field(10, [...titles, ...(t?.lead ?? []), ...oldLead, ...(t?.facts ?? []), ...(t?.story ?? []), ...oldStory], true)],
    })),
  };
}

let textsOnce: Promise<Record<string, SearchText>> | undefined;
let made: { of: Deed[]; list: Searchable[] } | undefined;

async function allSearchable(): Promise<Searchable[]> {
  textsOnce ??= readGenerated<Record<string, SearchText>>("search.json").catch((e) => {
    textsOnce = undefined;
    throw e;
  });
  const [deeds, texts] = await Promise.all([allDeeds(), textsOnce]);
  if (made?.of !== deeds) made = { of: deeds, list: deeds.map((d) => searchable(d, texts)) };
  return made.list;
}

export const MAX_QUERY = 200;

/** Every public deed that matches, best first. The full stories are searched only when no title, opening or key fact matches. */
export async function searchDeeds(query: string): Promise<CardEntry[]> {
  const q = query.trim().slice(0, MAX_QUERY);
  if (!q) return [];
  const deeds = await allSearchable();
  const strong = search(deeds.map((d) => d.doc), q);
  const found = strong.length ? strong : search(deeds.map((d) => d.story()), q);
  return found.map((i) => deeds[i].card);
}
