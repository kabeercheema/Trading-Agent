import { useEffect, useMemo, useState } from 'react'
import {
  Activity, AlertCircle, Bell, BellRing, BookOpen, CheckCircle2,
  ChevronRight, CircleDollarSign, FlaskConical, Gauge, KeyRound,
  LayoutDashboard, LockKeyhole, LogOut, Menu, Plus, Radio, Search,
  Settings, ShieldAlert, Target, TrendingDown, TrendingUp, X,
} from 'lucide-react'
import MarketChart from './MarketChart'
import { isActionableBuy, isQuoteFresh } from '../lib/uiSafety'
import {
  connectQuestrade, disconnectQuestrade, enterPosition, exitPosition,
  lockVault, runReplay, saveRisk, saveToken, saveWatchlist, searchSymbols,
} from '../lib/api'

const money = (value) => value == null ? '—' : new Intl.NumberFormat('en-CA', { style: 'currency', currency: 'CAD' }).format(value)
const number = (value) => value == null ? '—' : new Intl.NumberFormat('en-CA').format(value)
const shortTime = (value) => value ? new Intl.DateTimeFormat('en-CA', { hour: 'numeric', minute: '2-digit', second: '2-digit', timeZone: 'America/Toronto' }).format(new Date(value)) : '—'

function StatusPill({ connection }) {
  const connected = connection.state === 'CONNECTED'
  return <div className={`status-pill ${connected ? 'live' : 'offline'}`}><span />{connected ? 'LIVE FEED' : connection.state}</div>
}

function Sidebar({ state, selected, setSelected, openSettings, mobileOpen, closeMobile }) {
  return (
    <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>
      <div className="brand-lockup sidebar-brand"><div className="brand-mark"><span>N</span></div><div><strong>Northstar</strong><small>TSX advisor</small></div></div>
      <nav className="primary-nav">
        <button className="active"><LayoutDashboard size={17} />Live desk</button>
        <button onClick={() => document.getElementById('history')?.scrollIntoView({ behavior: 'smooth' })}><BookOpen size={17} />Journal</button>
      </nav>
      <div className="sidebar-section-heading"><span>WATCHLIST</span><small>{state.watchlist.length}/20</small></div>
      <div className="watchlist-list">
        {state.watchlist.map((item) => {
          const quote = state.quotes[item.symbol]
          const latest = [...state.advisories].reverse().find((entry) => entry.symbol === item.symbol)
          const active = selected === item.symbol
          return (
            <button key={item.symbol} className={`watch-row ${active ? 'active' : ''}`} onClick={() => { setSelected(item.symbol); closeMobile() }}>
              <span className="ticker-avatar">{item.symbol.slice(0, 2)}</span>
              <span className="watch-name"><strong>{item.symbol}</strong><small>{quote ? `${number(quote.volume)} vol` : 'Awaiting quote'}</small></span>
              <span className="watch-price"><strong>{quote ? quote.last.toFixed(2) : '—'}</strong><small className={latest?.action === 'BUY' ? 'positive' : latest?.action === 'SELL' ? 'negative' : ''}>{latest?.action || 'HOLD'}</small></span>
            </button>
          )
        })}
      </div>
      <button className="add-symbol" onClick={openSettings}><Plus size={15} />Manage watchlist</button>
      <div className="sidebar-bottom">
        <div className="privacy-chip"><LockKeyhole size={15} /><span><strong>Local & encrypted</strong><small>No trade permissions</small></span></div>
        <button className="icon-button" aria-label="Open settings" onClick={openSettings}><Settings size={18} /></button>
      </div>
    </aside>
  )
}

function AdvisoryPanel({ advisory, quote, quoteActionable, position, onEntered, onExited, notify }) {
  const [showEntry, setShowEntry] = useState(false)
  const [quantity, setQuantity] = useState(advisory?.suggested_shares ?? 1)
  const [entryPrice, setEntryPrice] = useState(quote?.last || '')
  const [exitPrice, setExitPrice] = useState(quote?.last || '')
  const action = advisory?.action || 'HOLD'
  const tone = action === 'BUY' ? 'buy' : action === 'SELL' ? 'sell' : 'hold'

  const markEntered = async () => {
    try {
      await enterPosition({
        symbol: advisory.symbol,
        entry_price: Number(entryPrice),
        quantity: Number(quantity),
        stop: advisory.stop,
        target_one: advisory.target_one,
        target_two: advisory.target_two,
        source_advisory_id: advisory.id,
      })
      setShowEntry(false)
      onEntered()
      notify('Position recorded locally. Northstar is now monitoring the exit plan.')
    } catch (error) { notify(error.message) }
  }

  const markExited = async () => {
    try {
      await exitPosition(position.symbol, { price: Number(exitPrice), reason: 'Manual exit' })
      onExited()
      notify('Position marked as exited.')
    } catch (error) { notify(error.message) }
  }

  const expired = advisory?.expires_at && new Date(advisory.expires_at) <= new Date()
  const actionableBuy = quoteActionable

  return (
    <section className={`panel advisory-panel ${tone}`}>
      <div className="panel-heading"><div><span className="eyebrow">CURRENT PLAN</span><h2>Advisory</h2></div><span className={`quality-badge ${advisory?.data_quality?.toLowerCase()}`}>{advisory?.data_quality || 'WARMING'}</span></div>
      <div className="advisory-action">
        <div className={`action-orb ${tone}`}>{action === 'BUY' ? <TrendingUp /> : action === 'SELL' ? <TrendingDown /> : <Activity />}</div>
        <div><span className="action-label">{action}</span><p>{advisory?.reason || 'Waiting for a closed five-minute candle.'}</p></div>
        <div className="score-ring" style={{ '--score': advisory?.setup_score || 0 }}><strong>{advisory?.setup_score || 0}</strong><small>SETUP</small></div>
      </div>
      {advisory?.indicators && <div className="reason-chips">{advisory.reason_codes.map((code) => <span key={code}><CheckCircle2 size={13} />{code.replaceAll('_', ' ')}</span>)}</div>}
      {advisory?.entry_low && (
        <div className="trade-plan-grid">
          <div><span>ENTRY ZONE</span><strong>{advisory.entry_low.toFixed(2)}–{advisory.entry_high.toFixed(2)}</strong></div>
          <div className="stop"><span>PROTECTIVE STOP</span><strong>{advisory.stop.toFixed(2)}</strong></div>
          <div><span>TARGET 1</span><strong>{advisory.target_one.toFixed(2)}</strong></div>
          <div><span>TARGET 2</span><strong>{advisory.target_two.toFixed(2)}</strong></div>
        </div>
      )}
      <div className="plan-meta"><span><Target size={15} />{advisory?.risk_reward ? `${advisory.risk_reward.toFixed(1)}R target` : 'No active levels'}</span><span><Gauge size={15} />{advisory?.suggested_shares != null ? `${advisory.suggested_shares} shares max` : 'Sizing disabled'}</span></div>
      {advisory?.expires_at && <div className={`plan-expiry ${expired ? 'expired' : ''}`}><span>{expired ? 'PLAN EXPIRED' : `VALID UNTIL ${shortTime(advisory.expires_at)}`}</span><small>{advisory.invalidation}</small></div>}
      {position ? (
        <div className="position-monitor"><div><span>MONITORING OPEN POSITION</span><strong>{position.quantity} @ {money(position.entry_price)}</strong></div><label className="exit-price">Actual exit<input type="number" min="0.01" step="0.01" value={exitPrice} onChange={(event) => setExitPrice(event.target.value)} /></label><button className="button danger subtle" disabled={!Number(exitPrice)} onClick={markExited}>Mark exited</button></div>
      ) : actionableBuy && quote ? (
        showEntry ? <div className="entry-confirm"><label>Actual price<input type="number" min="0.01" step="0.01" value={entryPrice} onChange={(event) => setEntryPrice(event.target.value)} /></label><label>Actual shares<input type="number" min="1" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label><button className="button primary" disabled={!Number(entryPrice) || !Number(quantity)} onClick={markEntered}>Record entry</button><button className="icon-button" onClick={() => setShowEntry(false)}><X size={16} /></button></div>
          : <button className="button primary wide" onClick={() => setShowEntry(true)}>I entered this trade <ChevronRight size={17} /></button>
      ) : null}
      <p className="advisory-footnote"><ShieldAlert size={14} /> Setup score is rule confluence—not a probability or promise of profit.</p>
    </section>
  )
}

function MarketStats({ quote, advisory }) {
  const spread = quote?.bid && quote?.ask ? ((quote.ask - quote.bid) / ((quote.ask + quote.bid) / 2)) * 100 : null
  const indicators = advisory?.indicators
  return (
    <div className="stats-strip">
      <div><span>BID</span><strong>{money(quote?.bid)}</strong><small>{number(quote?.bid_size)} sh</small></div>
      <div><span>ASK</span><strong>{money(quote?.ask)}</strong><small>{number(quote?.ask_size)} sh</small></div>
      <div><span>SPREAD</span><strong>{spread == null ? '—' : `${spread.toFixed(3)}%`}</strong><small>{spread != null && spread <= 0.15 ? 'Preferred' : 'Monitor'}</small></div>
      <div><span>VWAP</span><strong>{money(indicators?.vwap)}</strong><small>{quote && indicators ? `${quote.last >= indicators.vwap ? 'Above' : 'Below'} VWAP` : 'Warming'}</small></div>
      <div><span>RSI 14</span><strong>{indicators?.rsi14?.toFixed(1) || '—'}</strong><small>52–70 setup band</small></div>
      <div><span>VOLUME</span><strong>{number(quote?.volume)}</strong><small>Session cumulative</small></div>
    </div>
  )
}

function History({ advisories, selected }) {
  const rows = [...advisories].reverse().filter((item) => item.symbol === selected).slice(0, 12)
  return (
    <section className="panel history-panel" id="history">
      <div className="panel-heading"><div><span className="eyebrow">AUDIT TRAIL</span><h2>Recent decisions</h2></div><span className="muted">Strategy v1.0</span></div>
      <div className="history-table" role="table">
        <div className="history-row header" role="row"><span>Time</span><span>Action</span><span>Reason</span><span>Score</span><span>Quality</span></div>
        {rows.length === 0 && <div className="table-empty">No closed-bar decisions for {selected} yet.</div>}
        {rows.map((item) => <div className="history-row" role="row" key={item.id}><span>{shortTime(item.created_at)}</span><span><b className={`signal-tag ${item.action.toLowerCase()}`}>{item.action}</b></span><span>{item.reason}</span><span>{item.setup_score}</span><span>{item.data_quality}</span></div>)}
      </div>
    </section>
  )
}

function ReplayLab({ state, selected, notify }) {
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const run = async () => {
    const candles = (state.candles[selected] || []).filter((candle) => candle.interval_minutes === 5)
    if (candles.length < 21) { notify('Replay requires at least 21 five-minute candles.'); return }
    setBusy(true)
    try { setResult(await runReplay({ symbol: selected, candles, spread_bps: 10 })) } catch (error) { notify(error.message) } finally { setBusy(false) }
  }
  return <section className="panel replay-panel"><div className="replay-intro"><div className="setup-icon violet"><FlaskConical /></div><div><span className="eyebrow">RESEARCH MODE</span><h2>Replay the loaded session</h2><p>Run the exact strategy over stored candles without look-ahead. Results are research observations, not expected returns.</p></div><button className="button primary" disabled={busy} onClick={run}>{busy ? 'Running…' : 'Run replay'}</button></div>{result && <div className="replay-results"><div><strong>{result.bars_processed}</strong><span>Bars processed</span></div><div><strong>{result.signals.length}</strong><span>Non-HOLD signals</span></div><div><strong>{result.strategy_version}</strong><span>Strategy</span></div></div>}</section>
}

function SettingsDrawer({ state, close, refresh, notify }) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [token, setToken] = useState('')
  const [accountValue, setAccountValue] = useState(state.risk.account_value || '')
  const [riskPercent, setRiskPercent] = useState(state.risk.risk_percent)
  const [busy, setBusy] = useState(false)

  const run = async (operation, success) => { setBusy(true); try { await operation(); await refresh(); notify(success); return true } catch (error) { notify(error.message); return false } finally { setBusy(false) } }
  const find = async (event) => { event.preventDefault(); setBusy(true); try { setResults(await searchSymbols(query)) } catch (error) { notify(error.message) } finally { setBusy(false) } }
  const add = (item) => run(() => saveWatchlist([...state.watchlist, item]), `${item.symbol} added.`)
  const remove = (symbol) => run(() => saveWatchlist(state.watchlist.filter((item) => item.symbol !== symbol)), `${symbol} removed.`)
  const enableNotifications = async () => {
    if (!('Notification' in window)) { notify('This browser does not support desktop notifications.'); return }
    const permission = await Notification.requestPermission()
    notify(permission === 'granted' ? 'Desktop notifications enabled.' : 'Notification permission was not granted.')
  }
  const replaceToken = async () => {
    if (await run(() => saveToken(token), 'Token validated and replaced.')) setToken('')
  }

  return (
    <div className="drawer-backdrop" onMouseDown={(event) => event.target === event.currentTarget && close()}>
      <aside className="settings-drawer">
        <div className="drawer-heading"><div><span className="eyebrow">LOCAL CONTROL</span><h2>Settings</h2></div><button className="icon-button" onClick={close}><X size={18} /></button></div>
        <section><h3>Watchlist</h3><form className="symbol-search compact-search" onSubmit={find}><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search TSX" /><button>Find</button></form>{results.map((item) => <button className="settings-result" key={item.symbol_id} disabled={state.watchlist.some((entry) => entry.symbol === item.symbol) || state.watchlist.length >= 20} onClick={() => add(item)}><span><strong>{item.symbol}</strong><small>{item.description}</small></span><Plus size={15} /></button>)}<div className="settings-watchlist">{state.watchlist.map((item) => { const monitoring = state.positions.some((position) => position.symbol === item.symbol); return <span key={item.symbol}>{item.symbol}<button title={monitoring ? 'Exit the open position before removing this symbol' : 'Remove symbol'} onClick={() => remove(item.symbol)} disabled={state.watchlist.length === 1 || monitoring}><X size={12} /></button></span> })}</div></section>
        <section><h3>Risk sizing</h3><label className="field-label">Local account value</label><div className="input-wrap"><span>$</span><input type="number" min="1" value={accountValue} onChange={(event) => setAccountValue(event.target.value)} /></div><label className="field-label">Risk per plan</label><div className="input-wrap"><input type="number" min="0.1" max="2" step="0.1" value={riskPercent} onChange={(event) => setRiskPercent(event.target.value)} /><span>%</span></div><button className="button secondary wide" disabled={busy} onClick={() => run(() => saveRisk({ account_value: accountValue ? Number(accountValue) : null, risk_percent: Number(riskPercent), sizing_enabled: Boolean(accountValue), slippage_bps: state.risk.slippage_bps }), 'Risk settings saved.')}>Save risk settings</button></section>
        <section><h3>Questrade token</h3><p className="settings-copy">Replacing a token validates it before the encrypted vault is changed.</p><textarea className="token-input small" value={token} onChange={(event) => setToken(event.target.value)} placeholder="Paste replacement refresh token" /><button className="button secondary wide" disabled={busy || token.length < 16} onClick={replaceToken}>Validate replacement</button></section>
        <section><h3>Desktop alerts</h3><button className="button secondary wide" onClick={enableNotifications}><BellRing size={16} />Enable browser notifications</button></section>
        <section className="connection-controls"><h3>Session</h3>{state.connection.state === 'CONNECTED' ? <button className="button secondary wide" onClick={() => run(disconnectQuestrade, 'Market stream disconnected.')}><LogOut size={16} />Disconnect feed</button> : <button className="button secondary wide" onClick={() => run(connectQuestrade, 'Market connection started.')}><Radio size={16} />Connect feed</button>}<button className="button danger wide" onClick={() => run(lockVault, 'Vault locked.')}><KeyRound size={16} />Lock vault</button></section>
      </aside>
    </div>
  )
}

export default function Dashboard({ advisor, notify }) {
  const { state, refresh } = advisor
  const [selected, setSelected] = useState(state.watchlist[0]?.symbol || '')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [mode, setMode] = useState('live')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [clock, setClock] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setClock(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const activeSymbol = state.watchlist.some((item) => item.symbol === selected) ? selected : (state.watchlist[0]?.symbol || '')
  const quote = state.quotes[activeSymbol]
  const advisory = useMemo(() => [...state.advisories].reverse().find((item) => item.symbol === activeSymbol), [state.advisories, activeSymbol])
  const position = state.positions.find((item) => item.symbol === activeSymbol)
  const quoteFresh = isQuoteFresh(quote, clock)
  const quoteActionable = isActionableBuy(advisory, quote, clock)
  const qualityProblem = quote && (quote.delayed || quote.halted || !quoteFresh)

  return (
    <div className="app-shell">
      <Sidebar state={state} selected={activeSymbol} setSelected={setSelected} openSettings={() => setSettingsOpen(true)} mobileOpen={mobileOpen} closeMobile={() => setMobileOpen(false)} />
      <main className="workspace">
        <header className="topbar">
          <button className="mobile-menu" aria-label="Open navigation" onClick={() => setMobileOpen((current) => !current)}><Menu size={19} /></button>
          <div><span className="breadcrumb">LIVE DESK <ChevronRight size={12} /> <b>{activeSymbol}</b></span><h1>{state.watchlist.find((item) => item.symbol === activeSymbol)?.description || activeSymbol}</h1></div>
          <div className="topbar-actions"><div className="last-update"><small>LAST QUOTE</small><strong>{shortTime(quote?.received_at)}</strong></div><StatusPill connection={state.connection} /><button className="icon-button notification-button" onClick={() => 'Notification' in window && Notification.requestPermission()}><Bell size={18} /></button><button className="avatar-button" onClick={() => setSettingsOpen(true)}>LOCAL</button></div>
        </header>

        {(qualityProblem || state.connection.state === 'DEGRADED' || state.connection.state === 'ERROR') && <div className="warning-banner"><AlertCircle size={17} /><strong>Advisories paused.</strong><span>{quote?.delayed ? 'Questrade reports delayed data.' : quote?.halted ? `${activeSymbol} is halted.` : !quoteFresh && quote ? `${activeSymbol} has not received a quote in over 10 seconds.` : state.connection.message}</span></div>}

        <div className="mode-tabs"><button className={mode === 'live' ? 'active' : ''} onClick={() => setMode('live')}><Activity size={15} />Live workspace</button><button className={mode === 'replay' ? 'active' : ''} onClick={() => setMode('replay')}><FlaskConical size={15} />Replay lab</button></div>
        {mode === 'live' ? (
          <>
            <MarketStats quote={quote} advisory={advisory} />
            <div className="dashboard-grid">
              <section className="panel chart-panel"><MarketChart candles={state.candles[activeSymbol] || []} advisory={advisory} symbol={activeSymbol} /></section>
              <AdvisoryPanel key={`${activeSymbol}:${advisory?.id || 'none'}:${position?.id || 'none'}`} advisory={advisory} quote={quote} quoteActionable={quoteActionable} position={position} onEntered={refresh} onExited={refresh} notify={notify} />
            </div>
            <History advisories={state.advisories} selected={activeSymbol} />
          </>
        ) : <ReplayLab state={state} selected={activeSymbol} notify={notify} />}
        <footer className="workspace-footer"><span><CircleDollarSign size={14} />Research only · No transaction capability</span><span>All timestamps America/Toronto · Strategy tsx-vwap-momentum-1.0</span></footer>
      </main>
      {settingsOpen && <SettingsDrawer state={state} close={() => setSettingsOpen(false)} refresh={refresh} notify={notify} />}
    </div>
  )
}
