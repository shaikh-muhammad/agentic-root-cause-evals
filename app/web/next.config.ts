import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // The browser only ever talks to the console; /api is passed on to the API.
  rewrites: async () => [
    { source: "/api/:path*", destination: "http://api:8000/:path*" },
  ],
};

export default nextConfig;
