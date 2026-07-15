import { useCallback, useEffect, useRef, useState } from 'react'
import { getBootstrap } from '../lib/api'
import { isNotifiableAdvisory, isTorontoRegularSession, NotificationDeduper, staleQuoteSymbols } from '../lib/uiSafety'
import { reduceAdvisorEvent } from '../lib/stateEvents'

const notificationDeduper = new NotificationDeduper()

function maybeNotify(advisory) {
  if (!('Notification' in window) || !isNotifiableAdvisory(advisory) || Notification.permission !== 'granted') return
  const key = `${advisory.symbol}:${advisory.action}`
  const now = Date.now()
  if (!notificationDeduper.allow(key, advisory.id, now)) return
  const notification = new Notification(`${advisory.action} · ${advisory.symbol}`, {
    body: advisory.reason,
    icon: '/favicon.svg',
    tag: advisory.id,
  })
  notification.onclick = () => window.focus()
}

function maybeNotifyConnection(connection) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return
  if (!['DEGRADED', 'ERROR'].includes(connection?.state)) return
  const key = `connection:${connection.state}:${connection.message}`
  const now = Date.now()
  if (!notificationDeduper.allow(key, null, now)) return
  new Notification('Northstar market-data alert', {
    body: connection.message || 'The live market-data connection needs attention.',
    icon: '/favicon.svg',
    tag: key,
  })
}

function maybeNotifyStaleQuotes(quotes) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return
  const now = Date.now()
  if (!isTorontoRegularSession(now)) return
  for (const symbol of staleQuoteSymbols(quotes, now)) {
    const key = `stale:${symbol}`
    if (!notificationDeduper.allow(key, null, now)) continue
    new Notification(`Northstar stale quote · ${symbol}`, {
      body: `${symbol} has not received a quote in over 10 seconds. Advisories are paused for this symbol.`,
      icon: '/favicon.svg',
      tag: key,
    })
  }
}

function mergeEvent(current, event) {
  if (event.type === 'connection.status') maybeNotifyConnection(event.data)
  if (event.type === 'advisory.created') maybeNotify(event.data)
  return reduceAdvisorEvent(current, event)
}

export function useAdvisor() {
  const [state, setState] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const reconnectTimer = useRef(null)
  const socket = useRef(null)
  const quotes = useRef({})

  const refresh = useCallback(async () => {
    try {
      const payload = await getBootstrap()
      setState(payload)
      setError('')
      return payload
    } catch (requestError) {
      setError(requestError.message)
      throw requestError
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    getBootstrap().then((payload) => {
      if (!cancelled) {
        setState(payload)
        setError('')
        setLoading(false)
      }
    }).catch((requestError) => {
      if (!cancelled) {
        setError(requestError.message)
        setLoading(false)
      }
    })
    return () => { cancelled = true }
  }, [])

  const websocketEnabled = Boolean(state)
  const hasQuotes = Boolean(state?.quotes)
  const connectionState = state?.connection?.state
  useEffect(() => {
    quotes.current = state?.quotes || {}
  }, [state?.quotes])

  useEffect(() => {
    if (!hasQuotes || connectionState !== 'CONNECTED') return undefined
    const timer = window.setInterval(() => maybeNotifyStaleQuotes(quotes.current), 1000)
    return () => window.clearInterval(timer)
  }, [connectionState, hasQuotes])

  useEffect(() => {
    if (!websocketEnabled) return undefined
    let stopped = false
    let attempts = 0
    const open = () => {
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${protocol}//${window.location.host}/ws/v1/events`)
      socket.current = ws
      ws.onopen = () => { attempts = 0 }
      ws.onmessage = (message) => {
        try {
          const event = JSON.parse(message.data)
          setState((current) => mergeEvent(current, event))
        } catch {
          setError('A live update could not be read.')
        }
      }
      ws.onclose = () => {
        if (stopped) return
        attempts += 1
        reconnectTimer.current = window.setTimeout(open, Math.min(30000, 1000 * 2 ** attempts))
      }
    }
    open()
    return () => {
      stopped = true
      window.clearTimeout(reconnectTimer.current)
      socket.current?.close()
    }
  }, [websocketEnabled])

  return { state, setState, error, setError, loading, refresh }
}
