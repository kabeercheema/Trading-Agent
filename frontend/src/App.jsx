import { useState } from 'react'
import { AlertTriangle, LoaderCircle, X } from 'lucide-react'
import { useAdvisor } from './hooks/useAdvisor'
import Onboarding from './components/Onboarding'
import Dashboard from './components/Dashboard'

function App() {
  const advisor = useAdvisor()
  const [toast, setToast] = useState('')

  if (advisor.loading) {
    return (
      <main className="loading-screen">
        <div className="brand-mark"><span>N</span></div>
        <LoaderCircle className="spin" size={22} />
        <p>Starting your local advisor…</p>
      </main>
    )
  }

  if (!advisor.state) {
    return (
      <main className="loading-screen error-state">
        <AlertTriangle size={28} />
        <h1>Northstar could not start</h1>
        <p>{advisor.error || 'The local service is unavailable.'}</p>
        <button className="button primary" onClick={() => advisor.refresh()}>Try again</button>
      </main>
    )
  }

  const onboardingRequired = !advisor.state.consent_accepted
    || !advisor.state.vault?.exists
    || !advisor.state.vault?.unlocked
    || !advisor.state.vault?.has_token
    || advisor.state.watchlist?.length === 0

  return (
    <>
      {onboardingRequired ? (
        <Onboarding advisor={advisor} notify={setToast} />
      ) : (
        <Dashboard advisor={advisor} notify={setToast} />
      )}
      {(toast || advisor.error) && (
        <div className="toast" role="status">
          <span>{toast || advisor.error}</span>
          <button aria-label="Dismiss message" onClick={() => { setToast(''); advisor.setError('') }}><X size={16} /></button>
        </div>
      )}
    </>
  )
}

export default App
