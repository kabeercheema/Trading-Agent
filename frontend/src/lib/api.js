const JSON_HEADERS = { 'Content-Type': 'application/json' }

export async function api(path, options = {}) {
  const response = await fetch(`/api/v1${path}`, {
    ...options,
    headers: { ...JSON_HEADERS, ...(options.headers || {}) },
  })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const payload = await response.json()
      message = payload.detail || message
    } catch {
      // Preserve the safe generic message when the server did not return JSON.
    }
    throw new Error(message)
  }
  return response.status === 204 ? null : response.json()
}

export const getBootstrap = () => api('/bootstrap')
export const createVault = (passphrase) => api('/vault', { method: 'POST', body: JSON.stringify({ passphrase }) })
export const unlockVault = (passphrase) => api('/vault/unlock', { method: 'POST', body: JSON.stringify({ passphrase }) })
export const lockVault = () => api('/vault/lock', { method: 'POST' })
export const saveToken = (refreshToken) => api('/questrade/token', { method: 'PUT', body: JSON.stringify({ refresh_token: refreshToken }) })
export const connectQuestrade = () => api('/questrade/connect', { method: 'POST' })
export const disconnectQuestrade = () => api('/questrade/disconnect', { method: 'POST' })
export const acceptConsent = (accepted) => api('/onboarding/consent', { method: 'PUT', body: JSON.stringify({ accepted }) })
export const searchSymbols = (query) => api(`/symbols/search?q=${encodeURIComponent(query)}`)
export const saveWatchlist = (items) => api('/watchlist', { method: 'PUT', body: JSON.stringify({ items }) })
export const saveRisk = (risk) => api('/settings/risk', { method: 'PUT', body: JSON.stringify(risk) })
export const enterPosition = (position) => api('/positions', { method: 'POST', body: JSON.stringify(position) })
export const exitPosition = (symbol, payload) => api(`/positions/${encodeURIComponent(symbol)}/exit`, { method: 'POST', body: JSON.stringify(payload) })
export const runReplay = (payload) => api('/replay', { method: 'POST', body: JSON.stringify(payload) })
