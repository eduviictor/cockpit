import { cn } from "cn"

import { brand } from "@/lib/brand"

export function BrandMark({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2 font-heading text-lg font-semibold tracking-tight", className)}>
      <svg viewBox="0 0 24 24" aria-hidden className="size-6 text-primary">
        <rect x="3" y="5" width="12" height="3.5" rx="1.75" fill="currentColor" />
        <rect x="9" y="10.25" width="12" height="3.5" rx="1.75" fill="currentColor" opacity="0.55" />
        <rect x="3" y="15.5" width="18" height="3.5" rx="1.75" fill="currentColor" />
      </svg>
      {brand.name}
    </span>
  )
}
