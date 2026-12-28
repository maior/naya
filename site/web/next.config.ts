import type { NextConfig } from "next";

const API = process.env.NAYA_API ?? "http://127.0.0.1:9037";

const config: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  devIndicators: false,
  turbopack: { root: import.meta.dirname },
  // The page asks its own address, so the API needs to be reachable from this computer only.
  // Files of their own (site/try), made by site/try/make.py.
  redirects: async () => [{ source: "/try", destination: "/try/index.html", permanent: false }],
  rewrites: async () => [{ source: "/api/:path*", destination: `${API}/api/:path*` }],
};
export default config;
