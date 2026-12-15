import { appIcon } from "@/lib/app-icon"

const icons = { "32": 32, "192": 192, "512": 512, maskable: 512 } as const

export function generateImageMetadata() {
  return Object.entries(icons).map(([id, side]) => ({
    id,
    contentType: "image/png",
    size: { width: side, height: side },
  }))
}

export default async function Icon({ id }: { id: Promise<string> }) {
  const key = (await id) as keyof typeof icons
  return appIcon(icons[key], { maskable: key === "maskable" })
}
