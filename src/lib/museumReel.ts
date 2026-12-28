import fs from "node:fs/promises";
import path from "node:path";
import type { Entry } from "@/lib/data";
import { ytId } from "@/lib/youtube";
import { isReadyMuseum } from "@/lib/ready";

/**
 * 26.11: the written museum deeds (data/museum/<slug>.json) as the main page's
 * cinema reel and scroll feed. data/museum/reel.json holds one embeddable
 * YouTube video per deed, in the order the reel plays them.
 */
export type ReelCard = {
  slug: string;
  deed: string;
  deedEn?: string;
  year?: string;
  line: string;
  lineEn?: string;
  thumb: string;
};

type MuseumDoc = {
  schema?: string;
  check?: { passed?: unknown; counts?: { confirmed?: unknown } };
  deed?: string;
  year?: string;
  title?: string;
  trailer?: { text: string }[];
  media?: { url?: string; caption?: string; credit?: string; licence?: string }[];
};

const DIR = path.join(process.cwd(), "data", "museum");

async function readJson<T>(file: string): Promise<T | undefined> {
  try {
    return JSON.parse(await fs.readFile(path.join(DIR, file), "utf8")) as T;
  } catch {
    return undefined;
  }
}

export async function getMuseumReel(): Promise<{ entries: Entry[]; cards: ReelCard[]; sources: number }> {
  const reel = (await readJson<{ reel: { slug: string; video?: string; image?: string }[] }>("reel.json"))?.reel ?? [];
  const entries: Entry[] = [];
  const cards: ReelCard[] = [];
  let sources = 0;
  for (const { slug, video = "", image } of reel) {
    if (!/^[a-z0-9][a-z0-9-]*$/.test(slug)) continue;
    const [he, en] = await Promise.all([readJson<MuseumDoc & { sources?: unknown[] }>(`${slug}.json`), readJson<MuseumDoc>(`${slug}.en.json`)]);
    const id = ytId(video);
    // 10.12: a deed with no video at all may show one of its photos instead (Tomer)
    const photo = !id && image && /^https:\/\//.test(image) ? image : undefined;
    if (!he || he.schema !== "maasei-museum/1" || (!id && !photo)) continue;
    // 27.11: an unfinished page (src/lib/ready.ts) stays off the reel until it is done
    if (!isReadyMuseum(he, !!en)) continue;
    sources += Array.isArray(he.sources) ? he.sources.length : 0;
    const tr = (he.trailer ?? []).map((s) => s.text);
    const trEn = (en?.trailer ?? []).map((s) => s.text);
    const yearNum = parseInt(he.year ?? "", 10);
    // 27.11: the English file keeps the Hebrew name in "deed"; its English name is "title"
    const enName = [en?.title, en?.deed].find((x) => x && !/[֐-׿]/.test(x));
    // the picture says what it shows and whose it is, on the screen too
    const shot = photo ? he.media?.find((m) => m.url === photo) : undefined;
    const shotEn = photo ? en?.media?.find((m) => m.url === photo) : undefined;
    entries.push({
      id: `museum-${slug}`,
      href: `/museum/${slug}`,
      title: he.deed ?? he.title ?? slug,
      title_en: enName,
      description: tr.slice(0, 2).join(" "),
      description_en: trEn.length ? trEn.slice(0, 2).join(" ") : undefined,
      category: "תרומה לעולם",
      year: Number.isFinite(yearNum) ? yearNum : null,
      media_type: photo ? "image" : "video_embed",
      media_url: photo ?? video,
      source_url: "",
      source_label: "",
      photo_caption: shot?.caption,
      photo_caption_en: shotEn?.caption,
      photo_credit: shot ? [shot.credit, shot.licence].filter(Boolean).join(" · ") : undefined,
    } as Entry);
    cards.push({
      slug,
      deed: he.deed ?? slug,
      deedEn: enName,
      year: he.year,
      line: tr[0] ?? "",
      lineEn: trEn[0],
      thumb: photo ?? `https://i.ytimg.com/vi/${id}/hqdefault.jpg`,
    });
  }
  return { entries, cards, sources };
}
