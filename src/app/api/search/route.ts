import { NextRequest, NextResponse } from "next/server";
import { searchDeeds } from "@/lib/search";

// GET /api/search?q=… → { results: CardEntry[] }, best match first
export async function GET(req: NextRequest) {
  try {
    const results = await searchDeeds(req.nextUrl.searchParams.get("q") ?? "");
    return NextResponse.json({ results }, { headers: { "Cache-Control": "public, max-age=60, s-maxage=600" } });
  } catch (e) {
    console.error("[search]", e);
    return NextResponse.json({ error: "search unavailable" }, { status: 500 });
  }
}
