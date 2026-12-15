import type { NextConfig } from "next"

const nextConfig: NextConfig = {
  // the floating dev badge covers the sidebar footer in screenshots
  devIndicators: false,
  // the phone reaches the dev server through `tailscale serve` (see Makefile: remote)
  allowedDevOrigins: ["**.ts.net"],
  // the Python API listens only on loopback; same origin keeps EventSource and fetch simple
  async rewrites() {
    return [{ source: "/api/:path*", destination: "http://127.0.0.1:8787/api/:path*" }]
  },
  experimental: {
    // Attachments: up to 5 files of 10 MB each, base64 in JSON, through the /api rewrite.
    proxyClientMaxBodySize: "80mb",
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
}

export default nextConfig
