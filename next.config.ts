import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The /preview/[slug] route reads its deed from data/preview/<slug>.json with
  // fs at request time. The path is built at runtime, so tracing cannot see it
  // and the files would be left out of the deployment.
  outputFileTracingIncludes: {
    "/preview/[slug]": ["./data/preview/**"],
    // 26.11: the museum pages read data/museum/*.json the same way
    "/museum/[slug]": ["./data/museum/*.json"],
    // 30.12: the home page and the search read the list that scripts/deeds-index.mjs made for this build
    "/": ["./data/generated/deeds.json"],
    "/api/search": ["./data/generated/*.json"],
  },
  // 10.12: two pages told the same IsraAID Haiti story; they were merged into one (Tomer)
  async redirects() {
    return [{ source: "/museum/israid-haiti-earthquake-rescue", destination: "/museum/israaid-haiti-2010", permanent: true }];
  },
};

export default nextConfig;
