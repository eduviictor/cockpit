const TIME_ZONE = "America/Sao_Paulo"

const currency = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" })
const compactCurrency = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
  notation: "compact",
  maximumFractionDigits: 1,
})
const percent = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 1 })
const integer = new Intl.NumberFormat("pt-BR")
const dateTime = new Intl.DateTimeFormat("pt-BR", {
  timeZone: TIME_ZONE,
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
})
const shortDate = new Intl.DateTimeFormat("pt-BR", { timeZone: TIME_ZONE, day: "2-digit", month: "short" })
const clock = new Intl.DateTimeFormat("pt-BR", { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit" })
const weekdayClock = new Intl.DateTimeFormat("pt-BR", {
  timeZone: TIME_ZONE,
  weekday: "short",
  hour: "2-digit",
  minute: "2-digit",
})

// Values travel as integer cents and dates as UTC ISO strings; only the screen localizes them.
export const formatMoney = (cents: number) => currency.format(cents / 100)
export const formatMoneyCompact = (cents: number) => compactCurrency.format(cents / 100)
export const formatPercent = (ratio: number) => percent.format(ratio)
export const formatInteger = (value: number) => integer.format(value)
export const formatDateTime = (iso: string) => dateTime.format(new Date(iso))
export const formatShortDate = (iso: string) => shortDate.format(new Date(iso))
export const formatClock = (iso: string) => clock.format(new Date(iso))
const dayClock = new Intl.DateTimeFormat("pt-BR", {
  timeZone: TIME_ZONE,
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
})
// "06/12 10:48": short enough to sit beside a one-line summary on the phone.
export const formatDayClock = (iso: string) => dayClock.format(new Date(iso)).replace(",", "")

// "agora", "4 min", "1 h 12 min": how long a session has been waiting.
export function formatWaited(iso: string, now: number) {
  const minutes = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60_000))
  if (minutes < 1) return "agora"
  if (minutes < 60) return `${minutes} min`
  const rest = minutes % 60
  return rest ? `${Math.floor(minutes / 60)} h ${rest} min` : `${Math.floor(minutes / 60)} h`
}

export const minutesSince = (iso: string, now: number) => (now - new Date(iso).getTime()) / 60_000

// "agora", "há 12 min", "há 3 h", "ontem", "03 de dez.": when something last moved.
export function formatAgo(iso: string, now: number) {
  const minutes = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60_000))
  if (minutes < 1) return "agora"
  if (minutes < 60) return `há ${minutes} min`
  if (minutes < 24 * 60) return `há ${Math.floor(minutes / 60)} h`
  if (minutes < 48 * 60) return "ontem"
  return formatShortDate(iso)
}

// Within a day the hour is enough; further out the weekday says which one.
export function formatReset(iso: string, now: number) {
  const at = new Date(iso)
  return at.getTime() - now < 24 * 60 * 60_000 ? `às ${clock.format(at)}` : weekdayClock.format(at)
}

const compactCount = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 })
export const formatCount = (value: number) => compactCount.format(value)

// "45s", "1m 12s", "1h 03m": how long the running turn has taken, as the terminal shows it.
export function formatElapsed(iso: string, now: number) {
  const seconds = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ${String(seconds % 60).padStart(2, "0")}s`
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`
}
