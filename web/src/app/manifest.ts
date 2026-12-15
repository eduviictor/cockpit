import type { MetadataRoute } from "next"

import { brand } from "@/lib/brand"

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: brand.name,
    short_name: brand.name,
    description: brand.tagline,
    start_url: "/",
    display: "standalone",
    icons: [{ src: "/apple-icon", sizes: "180x180", type: "image/png" }],
  }
}
