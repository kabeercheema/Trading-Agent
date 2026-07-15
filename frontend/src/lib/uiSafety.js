export function isQuoteFresh(quote, nowMs, maxAgeMs = 10_000) {
  if (!quote?.received_at || !Number.isFinite(nowMs)) return false
  return Math.abs(nowMs - new Date(quote.received_at).getTime()) <= maxAgeMs
}

export function isActionableBuy(advisory, quote, nowMs) {
  if (!advisory || advisory.action !== 'BUY' || advisory.data_quality !== 'LIVE') return false
  if (advisory.suggested_shares === 0 || quote?.delayed || quote?.halted) return false
  if (advisory.expires_at && new Date(advisory.expires_at).getTime() <= nowMs) return false
  return isQuoteFresh(quote, nowMs)
}

const NOTIFIABLE_EXIT_CODES = new Set([
  'STOP_REACHED', 'TARGET_ONE_REACHED', 'TARGET_TWO_REACHED',
  'VWAP_LOST', 'EMA_BEARISH_CROSS',
])

export function isNotifiableAdvisory(advisory) {
  if (advisory?.action === 'BUY') return true
  return advisory?.action === 'SELL'
    && (advisory.reason_codes || []).some((code) => NOTIFIABLE_EXIT_CODES.has(code))
}

export function staleQuoteSymbols(quotes, nowMs) {
  return Object.values(quotes || {})
    .filter((quote) => !isQuoteFresh(quote, nowMs))
    .map((quote) => quote.symbol)
}

export function isTorontoRegularSession(nowMs) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/Toronto', weekday: 'short', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).formatToParts(new Date(nowMs)).map((part) => [part.type, part.value]),
  )
  if (['Sat', 'Sun'].includes(parts.weekday)) return false
  const minute = Number(parts.hour) * 60 + Number(parts.minute)
  const close = parts.month === '12' && parts.day === '24' ? 13 * 60 : 16 * 60
  return minute >= 9 * 60 + 30 && minute < close
}

export class NotificationDeduper {
  constructor(cooldownMs = 10 * 60 * 1000) {
    this.cooldownMs = cooldownMs
    this.ids = new Set()
    this.keys = new Map()
  }

  allow(key, id, nowMs) {
    if (id && this.ids.has(id)) return false
    if ((this.keys.get(key) || 0) > nowMs - this.cooldownMs) return false
    if (id) this.ids.add(id)
    this.keys.set(key, nowMs)
    return true
  }
}
