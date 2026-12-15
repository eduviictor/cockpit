import { defineConfig, globalIgnores } from "eslint/config"
import nextVitals from "eslint-config-next/core-web-vitals"
import nextTs from "eslint-config-next/typescript"

// Color comes only from the tokens in src/app/globals.css (see DESIGN.md). A literal color or a
// palette class (text-blue-500, bg-white) in a component is how a screen drifts off the standard.
const PALETTE =
  "slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|black|white"
const UTILITIES =
  "bg|text|border|ring|fill|stroke|from|via|to|outline|decoration|shadow|accent|caret|divide|placeholder"
// hex only where it is a color: a whole literal, inside an arbitrary value (bg-[#fff]) or after a colon;
// "Pedido #1234" and href="#faq" stay legal.
const HEX = "#[0-9a-fA-F]{3,8}"
const RAW_COLOR = `(^${HEX}$|\\[[^\\]]*${HEX}|:\\s*${HEX}\\b|\\b(rgba?|hsla?|oklch|oklab|lab|lch)\\(|\\b(${UTILITIES})-(${PALETTE})(-[0-9]{2,3})?\\b|\\b(${UTILITIES})-\\[(${PALETTE})\\])`
const message =
  "Use a design token (bg-primary, text-muted-foreground, bg-success...), never a literal color. See DESIGN.md."

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/components/ui/**"],
    rules: {
      "no-restricted-syntax": [
        "error",
        { selector: `Literal[value=/${RAW_COLOR}/]:not(JSXAttribute[name.name="href"] > Literal)`, message },
        { selector: `TemplateElement[value.raw=/${RAW_COLOR}/]`, message },
      ],
    },
  },
  globalIgnores([".next/**", "out/**", "build/**", "next-env.d.ts", "playwright-report/**", "test-results/**"]),
])

export default eslintConfig
