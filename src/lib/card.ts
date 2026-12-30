import type { Entry } from "@/lib/data";

/** What a catalog card shows, and nothing else: a full deed row is about 80 KB. */
export type CardEntry = Pick<
  Entry,
  | "id" | "href" | "title" | "title_en" | "description" | "description_en" | "category" | "categories" | "year"
  | "media_type" | "media_url" | "source_url" | "source_label" | "source_label_en" | "citations"
> & {
  // the year as the page writes it, when it is more than a number ("around 700 BCE")
  year_text?: string;
  year_text_en?: string;
  photo_caption?: string;
  photo_caption_en?: string;
  photo_credit?: string;
  act?: string;
  act_en?: string;
  ripple?: string;
  ripple_en?: string;
  // a museum page's sources, when the card has no citations of its own
  source_count?: number;
};

/** The year as a card shows it. */
export function yearLabel(e: Pick<CardEntry, "year" | "year_text" | "year_text_en">, lang: "he" | "en"): string {
  const text = lang === "en" ? e.year_text_en ?? e.year_text : e.year_text;
  return text ?? (e.year ? String(e.year) : "");
}

export function toCardEntry(e: Entry): CardEntry {
  return {
    id: e.id,
    href: e.href,
    title: e.title,
    title_en: e.title_en,
    description: e.description,
    description_en: e.description_en,
    category: e.category,
    categories: e.categories,
    year: e.year,
    media_type: e.media_type,
    media_url: e.media_url,
    source_url: e.source_url,
    source_label: e.source_label,
    source_label_en: e.source_label_en,
    // the card counts the citations, and its share text quotes the first
    citations: e.citations?.map((c, i) =>
      i === 0
        ? { quote: c.quote, quote_en: c.quote_en, source_label: c.source_label, source_url: c.source_url }
        : { quote: "", source_label: "", source_url: "" },
    ),
  };
}
