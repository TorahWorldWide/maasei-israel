import type { Metadata } from "next";
import { notFound } from "next/navigation";

// 14.12 test-branch only: the home page in many screen sizes at once, for screenshots.
// Remove before this branch goes live. Also hidden on the live site: returns 404 in production.
export const metadata: Metadata = { title: "device check", robots: { index: false, follow: false } };

const SETS: Record<string, [number, number, string][]> = {
  phones: [[360, 780, "Galaxy S"], [375, 667, "iPhone SE"], [390, 844, "iPhone 14"], [412, 915, "Pixel 7"], [430, 932, "iPhone Pro Max"]],
  tablets: [[768, 1024, "iPad"], [820, 1180, "iPad Air"], [1024, 768, "iPad landscape"]],
  laptops: [[1280, 720, "laptop"], [1366, 768, "laptop"], [1440, 900, "MacBook"], [1536, 864, "laptop"]],
  desktops: [[1920, 1080, "desktop"], [2560, 1440, "2K desktop"]],
};

export default async function DeviceCheck({ searchParams }: { searchParams: Promise<{ set?: string; scale?: string }> }) {
  if (process.env.VERCEL_ENV === "production") notFound();
  const sp = await searchParams;
  const touch = sp.set === "phones" || sp.set === "tablets" || !sp.set;
  const list = SETS[sp.set ?? "phones"] ?? SETS.phones;
  const scale = Number(sp.scale) || 1;
  return (
    <div dir="ltr" style={{ display: "flex", flexWrap: "wrap", gap: 24, padding: 16, background: "#e8e4dc", alignItems: "flex-start" }}>
      {list.map(([w, h, name]) => (
        <figure key={`${w}x${h}`} id={`d-${w}x${h}`} style={{ margin: 0 }}>
          <figcaption style={{ font: "600 14px system-ui", marginBottom: 6, color: "#222" }}>{name} {w}x{h}</figcaption>
          <div style={{ width: w * scale, height: h * scale, overflow: "hidden", border: "1px solid #999", background: "#000" }}>
            <iframe src="/" title={`${w}x${h}`} width={w} height={h} scrolling={touch ? "no" : undefined} style={{ border: 0, transform: `scale(${scale})`, transformOrigin: "0 0" }} />
          </div>
        </figure>
      ))}
    </div>
  );
}
