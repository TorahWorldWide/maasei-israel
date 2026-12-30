// Runs before every build (npm run build) and before npm run dev.
//
// Reads every deed in data/museum/ and writes the one list that the whole site shows:
//   data/generated/deeds.json   the theater, the list at the bottom, the categories, the years, the counts
//   data/generated/search.json  the text the search reads
// So a new deed needs only its own files, <slug>.json and <slug>.en.json (and its lead in data/leads).
//
// The build STOPS, and says which deed and why, when a deed that should be on the site would be
// missing from the theater, the years, the categories, a language or the search, or when a held deed got in.
import fs from "node:fs";
import path from "node:path";
import { CATEGORIES_BY_TYPE, museumCard, museumSearchText, readLeads, whyNotReady } from "../src/lib/deedRules.ts";
import { field, normalize, search } from "../src/lib/searchText.ts";

const ROOT = path.join(import.meta.dirname, "..");
const DIR = path.join(ROOT, "data", "museum");
const OUT = path.join(ROOT, "data", "generated");
const json = (...p) => JSON.parse(fs.readFileSync(path.join(ROOT, ...p), "utf8"));

const bar = json("src", "data", "ready-bar.json");
const leads = readLeads(json("data", "leads", "leads.json"), json("data", "leads", "grandfathered.json"));
const errors = [];
const waiting = [];
const deeds = [];

const files = new Set(fs.readdirSync(DIR));
const slugs = [...files].filter((f) => /^[a-z0-9][a-z0-9-]*\.json$/.test(f)).map((f) => f.slice(0, -5)).sort();
for (const f of files) {
  if (f.endsWith(".en.json") && !files.has(f.replace(".en.json", ".json"))) errors.push(`${f}: there is no Hebrew page beside it`);
}
for (const slug in bar.museum_held) {
  if (!slugs.includes(slug)) errors.push(`src/data/ready-bar.json holds "${slug}", but data/museum/${slug}.json does not exist (a typing mistake?)`);
}

for (const slug of slugs) {
  let he, en;
  try {
    he = json("data", "museum", `${slug}.json`);
    if (files.has(`${slug}.en.json`)) en = json("data", "museum", `${slug}.en.json`);
  } catch (e) {
    errors.push(`${slug}: the file cannot be read (${e.message})`);
    continue;
  }
  if (he.schema !== "maasei-museum/1") { errors.push(`${slug}: "schema" is not maasei-museum/1`); continue; }
  if (he.slug !== slug) { errors.push(`${slug}: "slug" inside the file says "${he.slug}"`); continue; }
  const why = whyNotReady(he, !!en, bar, leads);
  if (why.length) { waiting.push(`${slug}: ${why.join("; ")}`); continue; }

  const card = museumCard(he, en);
  if (!card.title) errors.push(`${slug}: no Hebrew name ("deed")`);
  if (!card.title_en) errors.push(`${slug}: no English name ("title" in ${slug}.en.json)`);
  if (!card.description || !card.description_en) errors.push(`${slug}: no opening text ("trailer") in both languages`);
  if (!card.categories.length) errors.push(`${slug}: "canonical_type" is "${he.canonical_type}", so no category shows it. Known: ${Object.keys(CATEGORIES_BY_TYPE).join(", ")}`);
  if (card.year === null && !he.year_unknown) errors.push(`${slug}: the years filter cannot read a year from "${he.year}". Write one, or add "year_unknown": true`);
  if (card.year !== null && card.year > new Date().getFullYear()) errors.push(`${slug}: the year ${card.year} is in the future`);
  if (!card.media_url) errors.push(`${slug}: no video and no picture, so the theater cannot show it`);
  deeds.push({
    slug,
    added: String(he.check.checked_at ?? "").slice(0, 10),
    videos: he.media.filter((m) => m.kind === "video").length,
    catalog_ids: he.catalog_ids,
    card,
    text: museumSearchText(he, en),
  });
}

// the newest deeds come first in the list; deeds of one day are mixed, not alphabetical
const mix = (s) => { let h = 7; for (const c of s) h = Math.imul(h ^ c.charCodeAt(0), 0x5bd1e995) >>> 0; return h; };
deeds.sort((a, b) => b.added.localeCompare(a.added) || mix(a.slug) - mix(b.slug));

// asked for a deed by either of its names, the search has to find it
for (const { slug, card, text: t } of deeds) {
  const doc = {
    titles: t.titles.map(normalize),
    fields: [field(100, t.titles, true), field(40, t.lead, true), field(30, t.facts, true)],
  };
  for (const name of [card.title, card.title_en]) {
    if (name && !search([doc], name).length) errors.push(`${slug}: the search does not find it by its name "${name}"`);
  }
}

const twins = deeds.flatMap((d) => d.catalog_ids ?? []);
if (new Set(twins).size !== twins.length) errors.push("two deeds carry the same id in catalog_ids");
for (const d of deeds) if (d.slug in bar.museum_held) errors.push(`${d.slug}: it is held, and it got into the list`);

if (errors.length) {
  console.error(`\nThe site was not built. ${errors.length} thing(s) to fix in the deeds:\n  - ${errors.join("\n  - ")}\n`);
  process.exit(1);
}

fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, "deeds.json"), JSON.stringify(deeds.map(({ text, ...d }) => (void text, d))));
fs.writeFileSync(path.join(OUT, "search.json"), JSON.stringify(Object.fromEntries(deeds.map((d) => [d.slug, d.text]))));
console.log(`${deeds.length} deeds on the site. ${waiting.length} are not:\n  - ${waiting.join("\n  - ")}`);
