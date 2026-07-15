const MAX_ITEMS = 200

export function reduceAdvisorEvent(current, event) {
  if (event.type === 'snapshot') return event.data
  const next = { ...current }
  if (event.type === 'connection.status') next.connection = event.data
  if (event.type === 'quote.updated') {
    next.quotes = { ...current.quotes, [event.data.symbol]: event.data }
  }
  if (event.type === 'candle.closed') {
    if (event.data.interval_minutes !== 5) return next
    const existing = current.candles?.[event.data.symbol] || []
    next.candles = {
      ...current.candles,
      [event.data.symbol]: [...existing, event.data].slice(-MAX_ITEMS),
    }
  }
  if (event.type === 'advisory.created') {
    next.advisories = [...(current.advisories || []), event.data].slice(-MAX_ITEMS)
  }
  if (event.type === 'watchlist.updated') next.watchlist = event.data.items
  if (event.type === 'risk.updated') next.risk = event.data
  if (event.type === 'position.updated') {
    const remaining = (current.positions || []).filter((position) => position.id !== event.data.id)
    next.positions = event.data.exited_at ? remaining : [...remaining, event.data]
  }
  return next
}
