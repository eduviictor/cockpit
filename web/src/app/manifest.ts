import type { MetadataRoute } from "next"

import { brand } from "@/lib/brand"

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: brand.name,
    short_name: brand.name,
    description: brand.tagline,
    start_url: "/",
    display: "standalone",
    // Same as the dark --background: the app opens on it, with no white flash.
    background_color: "#0b0e14", // eslint-disable-line no-restricted-syntax
    theme_color: "#0b0e14", // eslint-disable-line no-restricted-syntax
    icons: [
      { src: "/icon-192.png?v=2", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png?v=2", sizes: "512x512", type: "image/png" },
      { src: "/icon-maskable.png?v=2", sizes: "512x512", type: "image/png", purpose: "maskable" },
      { src: "/apple-touch-icon.png?v=2", sizes: "180x180", type: "image/png" },
    ],
  }
}
