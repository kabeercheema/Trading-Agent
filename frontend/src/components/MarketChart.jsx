import { useMemo } from 'react'

const WIDTH = 920
const HEIGHT = 450
const CHART_TOP = 20
const PRICE_BOTTOM = 290
const RSI_TOP = 310
const RSI_BOTTOM = 350
const VOLUME_TOP = 370
const VOLUME_BOTTOM = 430

function ema(values, period) {
  if (!values.length) return []
  const multiplier = 2 / (period + 1)
  const output = [values[0]]
  for (let index = 1; index < values.length; index += 1) {
    output.push(values[index] * multiplier + output[index - 1] * (1 - multiplier))
  }
  return output
}

function pathFor(values, x, y) {
  return values.map((value, index) => `${index === 0 ? 'M' : 'L'} ${x(index)} ${y(value)}`).join(' ')
}

function rsiSeries(values, period = 14) {
  return values.map((_, index) => {
    if (index < period) return null
    let gains = 0
    let losses = 0
    for (let cursor = index - period + 1; cursor <= index; cursor += 1) {
      const change = values[cursor] - values[cursor - 1]
      gains += Math.max(change, 0)
      losses += Math.max(-change, 0)
    }
    if (losses === 0) return 100
    return 100 - (100 / (1 + gains / losses))
  })
}

function formatTime(value) {
  return new Intl.DateTimeFormat('en-CA', { hour: 'numeric', minute: '2-digit', timeZone: 'America/Toronto' }).format(new Date(value))
}

export default function MarketChart({ candles = [], advisory, symbol }) {
  const data = useMemo(() => {
    const allFiveMinute = candles.filter((candle) => candle.interval_minutes === 5)
    if (!allFiveMinute.length) return []
    const dateFormatter = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Toronto', year: 'numeric', month: '2-digit', day: '2-digit' })
    const sessionDate = dateFormatter.format(new Date(allFiveMinute[allFiveMinute.length - 1].timestamp))
    const closes = allFiveMinute.map((candle) => candle.close)
    const ema9 = ema(closes, 9)
    const ema20 = ema(closes, 20)
    const rsi = rsiSeries(closes)
    const enriched = allFiveMinute.map((candle, index) => ({
      ...candle,
      ema9: ema9[index],
      ema20: ema20[index],
      rsi: rsi[index],
    }))
    const session = enriched.filter((candle) => dateFormatter.format(new Date(candle.timestamp)) === sessionDate)
    let cumulativeVolume = 0
    let cumulativeWeighted = 0
    return session.map((candle) => {
      const typical = (candle.high + candle.low + candle.close) / 3
      cumulativeVolume += candle.volume
      cumulativeWeighted += typical * candle.volume
      return {
        ...candle,
        vwap: candle.vwap || (cumulativeVolume ? cumulativeWeighted / cumulativeVolume : candle.close),
      }
    }).slice(-60)
  }, [candles])

  if (data.length === 0) {
    return (
      <div className="chart-empty">
        <div className="chart-pulse" />
        <strong>Waiting for five-minute candles</strong>
        <span>Historical warmup begins when the Questrade session connects.</span>
      </div>
    )
  }

  const levels = data.flatMap((candle) => [candle.low, candle.high])
  if (advisory?.stop) levels.push(advisory.stop, advisory.target_one, advisory.target_two)
  const minPrice = Math.min(...levels)
  const maxPrice = Math.max(...levels)
  const pad = Math.max((maxPrice - minPrice) * 0.08, maxPrice * 0.001)
  const low = minPrice - pad
  const high = maxPrice + pad
  const xStep = (WIDTH - 74) / Math.max(data.length, 1)
  const x = (index) => 10 + xStep * index + xStep / 2
  const y = (price) => CHART_TOP + ((high - price) / (high - low)) * (PRICE_BOTTOM - CHART_TOP)
  const maxVolume = Math.max(...data.map((candle) => candle.volume), 1)
  const latest = data[data.length - 1]
  const priceTicks = Array.from({ length: 5 }, (_, index) => low + ((high - low) * index) / 4)
  const timeIndexes = [0, Math.floor(data.length / 3), Math.floor((data.length * 2) / 3), data.length - 1]
  const yRsi = (value) => RSI_BOTTOM - (value / 100) * (RSI_BOTTOM - RSI_TOP)
  const rsiPoints = data.map((item, index) => item.rsi == null ? null : { value: item.rsi, index }).filter(Boolean)

  return (
    <div className="market-chart-wrap">
      <div className="chart-heading">
        <div><span>{symbol}</span><strong>{latest.close.toFixed(2)} <small>CAD</small></strong></div>
        <div className="chart-legend"><span className="legend-vwap">VWAP</span><span className="legend-fast">EMA 9</span><span className="legend-slow">EMA 20</span></div>
      </div>
      <svg className="market-chart" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${symbol} five-minute candlestick chart`}>
        <defs>
          <linearGradient id="volumeFade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#2dd4bf" stopOpacity=".42" /><stop offset="1" stopColor="#2dd4bf" stopOpacity=".05" /></linearGradient>
        </defs>
        {priceTicks.map((price) => (
          <g key={price}><line x1="0" x2={WIDTH - 58} y1={y(price)} y2={y(price)} className="chart-grid" /><text x={WIDTH - 50} y={y(price) + 4} className="axis-label">{price.toFixed(2)}</text></g>
        ))}
        {advisory?.entry_low && <rect x="0" width={WIDTH - 58} y={y(advisory.entry_high)} height={Math.max(1, y(advisory.entry_low) - y(advisory.entry_high))} className="entry-zone" />}
        {data.map((candle, index) => {
          const rising = candle.close >= candle.open
          const bodyTop = y(Math.max(candle.open, candle.close))
          const bodyHeight = Math.max(2, Math.abs(y(candle.open) - y(candle.close)))
          return (
            <g key={`${candle.timestamp}-${index}`} className={rising ? 'candle up' : 'candle down'}>
              <line x1={x(index)} x2={x(index)} y1={y(candle.high)} y2={y(candle.low)} />
              <rect x={x(index) - Math.max(2, xStep * 0.29)} y={bodyTop} width={Math.max(4, xStep * 0.58)} height={bodyHeight} rx="1" />
              <rect x={x(index) - Math.max(2, xStep * 0.29)} y={VOLUME_BOTTOM - (candle.volume / maxVolume) * (VOLUME_BOTTOM - VOLUME_TOP)} width={Math.max(4, xStep * 0.58)} height={(candle.volume / maxVolume) * (VOLUME_BOTTOM - VOLUME_TOP)} className="volume-bar" />
            </g>
          )
        })}
        <path d={pathFor(data.map((item) => item.vwap), x, y)} className="indicator-line vwap-line" />
        <path d={pathFor(data.map((item) => item.ema9), x, y)} className="indicator-line ema-fast" />
        <path d={pathFor(data.map((item) => item.ema20), x, y)} className="indicator-line ema-slow" />
        {advisory?.stop && <g><line x1="0" x2={WIDTH - 58} y1={y(advisory.stop)} y2={y(advisory.stop)} className="plan-level stop-level" /><text x="8" y={y(advisory.stop) - 5} className="level-label stop-text">STOP {advisory.stop.toFixed(2)}</text></g>}
        {advisory?.target_one && <g><line x1="0" x2={WIDTH - 58} y1={y(advisory.target_one)} y2={y(advisory.target_one)} className="plan-level target-level" /><text x="8" y={y(advisory.target_one) - 5} className="level-label target-text">T1 {advisory.target_one.toFixed(2)}</text></g>}
        {advisory?.target_two && <g><line x1="0" x2={WIDTH - 58} y1={y(advisory.target_two)} y2={y(advisory.target_two)} className="plan-level target-two-level" /><text x="8" y={y(advisory.target_two) - 5} className="level-label target-text">T2 {advisory.target_two.toFixed(2)}</text></g>}
        {advisory?.action === 'BUY' && <polygon points={`${x(data.length - 1)},${y(latest.low) + 5} ${x(data.length - 1) - 5},${y(latest.low) + 14} ${x(data.length - 1) + 5},${y(latest.low) + 14}`} className="buy-marker" />}
        <line x1="0" x2={WIDTH - 58} y1={yRsi(70)} y2={yRsi(70)} className="rsi-guide" /><line x1="0" x2={WIDTH - 58} y1={yRsi(30)} y2={yRsi(30)} className="rsi-guide" />
        {rsiPoints.length > 1 && <path d={pathFor(rsiPoints.map((point) => point.value), (index) => x(rsiPoints[index].index), yRsi)} className="rsi-line" />}
        <text x="4" y={RSI_TOP + 8} className="axis-label">RSI 14</text><text x={WIDTH - 50} y={yRsi(70) + 3} className="axis-label">70</text><text x={WIDTH - 50} y={yRsi(30) + 3} className="axis-label">30</text>
        {timeIndexes.map((index) => data[index] && <text key={index} x={x(index)} y={HEIGHT - 2} textAnchor="middle" className="axis-label">{formatTime(data[index].timestamp)}</text>)}
      </svg>
    </div>
  )
}
