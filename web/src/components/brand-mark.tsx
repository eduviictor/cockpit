import { cn } from "cn"

import { brand } from "@/lib/brand"

type Colors = { sky: string; ground: string; ring: string; wings: string }

// An artificial horizon, banked a little: the sky, the ground and the aircraft symbol.
// No clipPath, so the home-screen icon (rendered by next/og) draws the same shapes.
export function Horizon({ colors, size }: { colors: Colors; size?: number }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden className={size ? undefined : "size-6"}>
      <circle cx="16" cy="16" r="13" fill={colors.sky} />
      <path d="M3.57 19.8 L28.86 14.11 A13 13 0 0 1 3.57 19.8 Z" fill={colors.ground} />
      <circle cx="16" cy="16" r="13" fill="none" stroke={colors.ring} strokeWidth="2" />
      <path
        d="M6.5 17 H12.5 L16 20 L19.5 17 H25.5"
        fill="none"
        stroke={colors.wings}
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="16" cy="17" r="1.6" fill={colors.wings} />
    </svg>
  )
}

const onPage: Colors = {
  sky: "color-mix(in srgb, var(--foreground) 16%, transparent)",
  ground: "color-mix(in srgb, var(--foreground) 55%, transparent)",
  ring: "var(--foreground)",
  wings: "var(--primary)",
}

export function BrandMark({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2 font-heading text-lg font-bold tracking-tight", className)}>
      <Horizon colors={onPage} />
      {brand.name}
    </span>
  )
}
