import test from 'node:test'
import assert from 'node:assert/strict'

import { reduceAdvisorEvent } from '../src/lib/stateEvents.js'

const base = { quotes: {}, candles: { 'RY.TO': [] }, advisories: [], positions: [], watchlist: [], connection: {} }

test('event reducer keeps chart data to closed five-minute bars', () => {
  const oneMinute = reduceAdvisorEvent(base, { type: 'candle.closed', data: { symbol: 'RY.TO', interval_minutes: 1 } })
  assert.deepEqual(oneMinute.candles['RY.TO'], [])
  const fiveMinute = reduceAdvisorEvent(base, { type: 'candle.closed', data: { symbol: 'RY.TO', interval_minutes: 5, close: 100 } })
  assert.equal(fiveMinute.candles['RY.TO'].length, 1)
})

test('manual position events add and remove the same local record', () => {
  const entered = reduceAdvisorEvent(base, { type: 'position.updated', data: { id: 'p1', symbol: 'RY.TO', exited_at: null } })
  assert.equal(entered.positions.length, 1)
  const exited = reduceAdvisorEvent(entered, { type: 'position.updated', data: { id: 'p1', symbol: 'RY.TO', exited_at: '2026-07-13T15:00:00Z' } })
  assert.equal(exited.positions.length, 0)
})
