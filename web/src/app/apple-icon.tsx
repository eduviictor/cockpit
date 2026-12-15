import { ImageResponse } from "next/og"

export const size = { width: 180, height: 180 }
export const contentType = "image/png"

// The home-screen icon is a PNG rendered outside the page, so CSS tokens do not reach it.
/* eslint-disable no-restricted-syntax -- same values as --background and --primary in globals.css (dark) */
const paper = "#0b0e14"
const ink = "#3b82f6"
/* eslint-enable no-restricted-syntax */

export default function AppleIcon() {
  return new ImageResponse(
    <div style={{ display: "flex", width: "100%", height: "100%", background: paper }}>
      <svg viewBox="0 0 24 24" width="180" height="180">
        <rect x="3" y="5" width="12" height="3.5" rx="1.75" fill={ink} />
        <rect x="9" y="10.25" width="12" height="3.5" rx="1.75" fill={ink} opacity="0.55" />
        <rect x="3" y="15.5" width="18" height="3.5" rx="1.75" fill={ink} />
      </svg>
    </div>,
    size,
  )
}
