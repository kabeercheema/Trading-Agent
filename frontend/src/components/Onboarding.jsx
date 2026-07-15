import { useMemo, useState } from 'react'
import {
  Bell, Check, ChevronRight, Database, KeyRound, LockKeyhole,
  Radio, Search, ShieldCheck, Sparkles, X,
} from 'lucide-react'
import {
  acceptConsent, connectQuestrade, createVault, saveRisk, saveToken,
  saveWatchlist, searchSymbols, unlockVault,
} from '../lib/api'

const disclosures = [
  'Northstar provides research signals, not personalized financial advice or guaranteed outcomes.',
  'I remain responsible for every trading decision and Northstar can never place an order.',
  'Day trading can result in rapid and substantial losses, including the entire amount committed.',
]

export default function Onboarding({ advisor, notify }) {
  const { state, refresh, setError } = advisor
  const [busy, setBusy] = useState(false)
  const [checks, setChecks] = useState([false, false, false])
  const [passphrase, setPassphrase] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [token, setToken] = useState('')
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [selected, setSelected] = useState([])
  const [accountValue, setAccountValue] = useState('')
  const [riskPercent, setRiskPercent] = useState('0.5')
  const [realtimeConfirmed, setRealtimeConfirmed] = useState(false)
  const [notificationStatus, setNotificationStatus] = useState(
    'Notification' in window ? Notification.permission : 'unsupported',
  )

  const stage = useMemo(() => {
    if (!state.consent_accepted) return 1
    if (!state.vault.exists || !state.vault.unlocked) return 2
    if (!state.vault.has_token) return 3
    return 4
  }, [state])

  const run = async (operation, message) => {
    setBusy(true)
    setError('')
    try {
      await operation()
      await refresh()
      if (message) notify(message)
      return true
    } catch (error) {
      setError(error.message)
      return false
    } finally {
      setBusy(false)
    }
  }

  const submitDisclosure = () => run(
    () => acceptConsent(checks.every(Boolean)),
    'Risk disclosure accepted locally.',
  )

  const submitVault = async () => {
    if (!state.vault.exists && passphrase !== confirmation) {
      setError('Passphrases do not match.')
      return
    }
    const succeeded = await run(
      () => state.vault.exists ? unlockVault(passphrase) : createVault(passphrase),
      state.vault.exists ? 'Vault unlocked.' : 'Encrypted vault created.',
    )
    if (succeeded) {
      setPassphrase('')
      setConfirmation('')
    }
  }

  const submitToken = async () => {
    const succeeded = await run(
      () => saveToken(token),
      'Questrade token validated and stored in the encrypted vault.',
    )
    if (succeeded) setToken('')
  }

  const doSearch = async (event) => {
    event.preventDefault()
    if (!query.trim()) return
    setBusy(true)
    try {
      setResults(await searchSymbols(query.trim()))
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  const toggleSymbol = (item) => {
    setSelected((current) => current.some((entry) => entry.symbol === item.symbol)
      ? current.filter((entry) => entry.symbol !== item.symbol)
      : current.length < 20 ? [...current, item] : current)
  }

  const finish = () => run(async () => {
    await saveRisk({
      account_value: accountValue ? Number(accountValue) : null,
      risk_percent: Number(riskPercent),
      sizing_enabled: Boolean(accountValue),
      slippage_bps: 5,
    })
    await saveWatchlist(selected)
    await connectQuestrade()
  }, 'Your local advisory workspace is ready.')

  const requestNotifications = async () => {
    if (!('Notification' in window)) return
    setNotificationStatus(await Notification.requestPermission())
  }

  return (
    <main className="onboarding-shell">
      <section className="onboarding-aside">
        <div className="brand-lockup">
          <div className="brand-mark"><span>N</span></div>
          <div><strong>Northstar</strong><small>TSX day-trading advisor</small></div>
        </div>
        <div className="onboarding-copy">
          <span className="eyebrow">PRIVATE BETA · LOCAL FIRST</span>
          <h1>Clear signals.<br />Your decisions.</h1>
          <p>Explainable five-minute trade plans from your own Questrade market feed. No order access. No cloud sync.</p>
        </div>
        <div className="security-note">
          <ShieldCheck size={20} />
          <div><strong>Stays on this computer</strong><span>Tokens are encrypted before they touch disk.</span></div>
        </div>
      </section>

      <section className="onboarding-main">
        <div className="stepper" aria-label="Setup progress">
          {['Risk', 'Vault', 'Questrade', 'Workspace'].map((label, index) => (
            <div key={label} className={`step ${stage > index + 1 ? 'done' : ''} ${stage === index + 1 ? 'active' : ''}`}>
              <span>{stage > index + 1 ? <Check size={14} /> : index + 1}</span><small>{label}</small>
            </div>
          ))}
        </div>

        {stage === 1 && (
          <div className="setup-card">
            <div className="setup-icon amber"><ShieldCheck /></div>
            <span className="eyebrow">BEFORE YOU BEGIN</span>
            <h2>Trading decisions stay with you</h2>
            <p className="lede">Northstar surfaces deterministic research signals. It does not know your complete financial situation and cannot assess suitability.</p>
            <div className="check-list">
              {disclosures.map((text, index) => (
                <label key={text} className="check-row">
                  <input type="checkbox" checked={checks[index]} onChange={(event) => setChecks((current) => current.map((value, itemIndex) => itemIndex === index ? event.target.checked : value))} />
                  <span className="custom-check"><Check size={13} /></span><span>{text}</span>
                </label>
              ))}
            </div>
            <button className="button primary wide" disabled={!checks.every(Boolean) || busy} onClick={submitDisclosure}>
              I understand and accept <ChevronRight size={17} />
            </button>
          </div>
        )}

        {stage === 2 && (
          <div className="setup-card">
            <div className="setup-icon blue"><LockKeyhole /></div>
            <span className="eyebrow">LOCAL SECURITY</span>
            <h2>{state.vault.exists ? 'Unlock your token vault' : 'Create your token vault'}</h2>
            <p className="lede">Your passphrase derives the encryption key. It is held only in memory and cannot be recovered.</p>
            <label className="field-label">Vault passphrase</label>
            <div className="input-wrap"><KeyRound size={17} /><input type="password" autoComplete="new-password" value={passphrase} onChange={(event) => setPassphrase(event.target.value)} placeholder="At least 12 characters" /></div>
            {!state.vault.exists && <><label className="field-label">Confirm passphrase</label><div className="input-wrap"><KeyRound size={17} /><input type="password" autoComplete="new-password" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} placeholder="Repeat your passphrase" /></div></>}
            <button className="button primary wide" disabled={passphrase.length < 12 || busy} onClick={submitVault}>
              {state.vault.exists ? 'Unlock vault' : 'Create encrypted vault'} <ChevronRight size={17} />
            </button>
          </div>
        )}

        {stage === 3 && (
          <div className="setup-card">
            <div className="setup-icon green"><Radio /></div>
            <span className="eyebrow">MARKET DATA</span>
            <h2>Connect your Questrade feed</h2>
            <p className="lede">Paste a personal refresh token with market-data permission only. It is validated before replacing anything in your vault.</p>
            <div className="notice compact"><Database size={17} /><span>Northstar never requests account or trading access. Access tokens rotate automatically during a session.</span></div>
            <label className="field-label">Personal refresh token</label>
            <textarea className="token-input" value={token} onChange={(event) => setToken(event.target.value)} placeholder="Paste token here" spellCheck="false" />
            <p className="field-help">Questrade warns that using its Level 1 stream may pause data in another IQ platform session.</p>
            <button className="button primary wide" disabled={token.trim().length < 16 || busy} onClick={submitToken}>
              Validate and encrypt token <ChevronRight size={17} />
            </button>
          </div>
        )}

        {stage === 4 && (
          <div className="setup-card workspace-step">
            <div className="setup-icon violet"><Sparkles /></div>
            <span className="eyebrow">YOUR WORKSPACE</span>
            <h2>Choose the TSX names you follow</h2>
            <>
                <form className="symbol-search" onSubmit={doSearch}><Search size={18} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search TSX ticker or company" /><button disabled={busy}>Search</button></form>
                <div className="symbol-results">
                  {results.length === 0 && <p className="empty-copy">Search for a TSX stock or ETF. You can select up to 20.</p>}
                  {results.map((item) => {
                    const active = selected.some((entry) => entry.symbol === item.symbol)
                    return <button type="button" className={`symbol-result ${active ? 'selected' : ''}`} key={item.symbol_id} onClick={() => toggleSymbol(item)}><span><strong>{item.symbol}</strong><small>{item.description}</small></span><span>{active ? <Check size={16} /> : '+'}</span></button>
                  })}
                </div>
                {selected.length > 0 && <div className="selected-symbols">{selected.map((item) => <span key={item.symbol}>{item.symbol}<button aria-label={`Remove ${item.symbol}`} onClick={() => toggleSymbol(item)}><X size={12} /></button></span>)}</div>}
                <label className="check-row realtime-check"><input type="checkbox" checked={realtimeConfirmed} onChange={(event) => setRealtimeConfirmed(event.target.checked)} /><span className="custom-check"><Check size={13} /></span><span>I have a Questrade real-time market-data package. I understand Northstar will visibly pause all advice if Questrade reports delayed quotes.</span></label>
                <div className="risk-grid">
                  <label><span>Local account value <em>optional</em></span><div className="input-wrap"><span>$</span><input type="number" min="1" value={accountValue} onChange={(event) => setAccountValue(event.target.value)} placeholder="25,000" /></div></label>
                  <label><span>Risk budget per plan</span><div className="input-wrap"><input type="number" min="0.1" max="2" step="0.1" value={riskPercent} onChange={(event) => setRiskPercent(event.target.value)} /><span>%</span></div></label>
                </div>
                <button className="button secondary wide notification-optin" type="button" onClick={requestNotifications} disabled={notificationStatus === 'granted' || notificationStatus === 'unsupported'}><Bell size={16} />{notificationStatus === 'granted' ? 'Desktop alerts enabled' : notificationStatus === 'denied' ? 'Alerts blocked in browser settings' : notificationStatus === 'unsupported' ? 'Alerts unsupported by this browser' : 'Enable desktop alerts (optional)'}</button>
                <button className="button primary wide" disabled={selected.length === 0 || !realtimeConfirmed || busy} onClick={finish}>Enter Northstar <ChevronRight size={17} /></button>
              </>
          </div>
        )}

        <div className="local-footer"><Bell size={14} /> Browser alerts work only while Northstar is open and can be changed later in Settings.</div>
      </section>
    </main>
  )
}
