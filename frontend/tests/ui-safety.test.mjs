import test from 'node:test'
import assert from 'node:assert/strict'

import { isActionableBuy, isNotifiableAdvisory, isQuoteFresh, isTorontoRegularSession, NotificationDeduper, staleQuoteSymbols } from '../src/lib/uiSafety.js'

const now = Date.parse('2026-07-13T14:30:00Z')
const quote = { received_at: '2026-07-13T14:29:55Z', delayed: false, halted: false }
const advisory = { action: 'BUY', data_quality: 'LIVE', suggested_shares: 10, expires_at: '2026-07-13T14:35:00Z' }

test('quote freshness blocks stale, future-skewed, delayed, and halted entry actions', () => {
  assert.equal(isQuoteFresh(quote, now), true)
  assert.equal(isQuoteFresh({ ...quote, received_at: '2026-07-13T14:29:49Z' }, now), false)
  assert.equal(isQuoteFresh({ ...quote, received_at: '2026-07-13T14:30:11Z' }, now), false)
  assert.equal(isActionableBuy(advisory, quote, now), true)
  assert.equal(isActionableBuy(advisory, { ...quote, delayed: true }, now), false)
  assert.equal(isActionableBuy(advisory, { ...quote, halted: true }, now), false)
  assert.equal(isActionableBuy({ ...advisory, expires_at: '2026-07-13T14:30:00Z' }, quote, now), false)
})

test('notification policy deduplicates ids and applies symbol/action cooldown', () => {
  const policy = new NotificationDeduper(600_000)
  assert.equal(policy.allow('RY.TO:BUY', 'one', now), true)
  assert.equal(policy.allow('RY.TO:BUY', 'one', now + 1), false)
  assert.equal(policy.allow('RY.TO:BUY', 'two', now + 599_999), false)
  assert.equal(policy.allow('RY.TO:SELL', 'three', now + 1), true)
  assert.equal(policy.allow('RY.TO:BUY', 'two', now + 600_001), true)
})

test('notification allowlist excludes HOLD and scheduled end-of-day exits', () => {
  assert.equal(isNotifiableAdvisory({ action: 'BUY', reason_codes: [] }), true)
  assert.equal(isNotifiableAdvisory({ action: 'SELL', reason_codes: ['STOP_REACHED'] }), true)
  assert.equal(isNotifiableAdvisory({ action: 'SELL', reason_codes: ['EMA_BEARISH_CROSS'] }), true)
  assert.equal(isNotifiableAdvisory({ action: 'SELL', reason_codes: ['END_OF_DAY_EXIT'] }), false)
  assert.equal(isNotifiableAdvisory({ action: 'HOLD', reason_codes: [] }), false)
  assert.deepEqual(staleQuoteSymbols({ RY: { ...quote, symbol: 'RY' }, BNS: { ...quote, symbol: 'BNS', received_at: '2026-07-13T14:29:40Z' } }, now), ['BNS'])
})

test('stale alerts are limited to Toronto regular session including early close', () => {
  assert.equal(isTorontoRegularSession(Date.parse('2026-07-13T14:00:00Z')), true)
  assert.equal(isTorontoRegularSession(Date.parse('2026-07-12T14:00:00Z')), false)
  assert.equal(isTorontoRegularSession(Date.parse('2026-12-24T17:59:00Z')), true)
  assert.equal(isTorontoRegularSession(Date.parse('2026-12-24T18:00:00Z')), false)
})
