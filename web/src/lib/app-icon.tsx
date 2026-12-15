import { ImageResponse } from "next/og"

import { Horizon } from "@/components/brand-mark"

// Icons are PNGs rendered outside the page, so CSS tokens do not reach them.
/* eslint-disable no-restricted-syntax -- dark --background and --primary of globals.css, and the dark mark */
const paper = "#0b0e14"
const colors = { sky: "#3d5a7a", ground: "#121922", ring: "#5b7391", wings: "#f062d8" }
/* eslint-enable no-restricted-syntax */

// A maskable icon is cropped to a circle by Android: the mark keeps inside the 80% safe zone.
export function appIcon(size: number, { maskable = false } = {}) {
  const mark = Math.round(size * (maskable ? 0.62 : 0.84))
  return new ImageResponse(
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        width: "100%",
        height: "100%",
        background: paper,
      }}
    >
      <Horizon colors={colors} size={mark} />
    </div>,
    { width: size, height: size },
  )
}
