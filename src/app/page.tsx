import { getApprovedEntries, getOverview } from "@/lib/data";
import Feed from "@/components/Feed";
import Theater from "@/components/Theater";
import OverviewPanel from "@/components/OverviewPanel";
import SiteHeader from "@/components/SiteHeader";
import SiteFooter from "@/components/SiteFooter";
import CatalogHeading from "@/components/CatalogHeading";
import MuseumEntrance from "@/components/MuseumEntrance";
import { getMuseumReel } from "@/lib/museumReel";

export const dynamic = "force-dynamic";

export default async function Home({
  searchParams,
}: {
  searchParams: Promise<{ era?: string; cat?: string; q?: string }>;
}) {
  const [entries, overview, params, reel] = await Promise.all([
    getApprovedEntries(),
    getOverview(),
    searchParams,
    getMuseumReel(),
  ]);
  const initialEras = params.era?.split(",").filter(Boolean) ?? [];

  return (
    <div className="min-h-screen flex flex-col">
      <SiteHeader />

      {/* 26.11: the cinema reel of the written museum deeds (videos play one after
          another), then the deeds as a scroll feed.
          9.12 (Tomer): the one-line crown moved BELOW the reel, so the screen and the
          deed's title under it sit higher and the whole title is always in view. */}
      <div id="theater" className="scroll-mt-16">
        <Theater entries={reel.entries.length ? reel.entries : entries} stats={{ deeds: reel.cards.length, sources: reel.sources }} />
      </div>

      <MuseumEntrance deeds={reel.cards.length} sources={reel.sources} />

      {/* Catalog — stays navy, no white break */}
      <main id="catalog" className="flex-1 w-full scroll-mt-20 relative">
        <div className="max-w-6xl mx-auto w-full px-4 sm:px-6 py-14">
          <CatalogHeading />
          <Feed entries={entries} initialEras={initialEras} initialCat={params.cat} initialQuery={params.q ?? ""} />
        </div>
      </main>

      {/* The historian's big-picture overview (renders once written) */}
      {overview && <OverviewPanel overview={overview} />}

      <SiteFooter entryCount={entries.length} />
    </div>
  );
}
