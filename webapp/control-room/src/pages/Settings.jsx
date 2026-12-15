import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { Avatar } from '../ui.jsx'

export default function Settings({ me, settings, updateSettings, refresh, crew }) {
  const [config, setConfig] = useState(null)
  const [confirming, setConfirming] = useState(false)
  const [message, setMessage] = useState('')
  const [schedule, setSchedule] = useState(null)

  useEffect(() => {
    api.config().then(setConfig).catch(() => {})
    api.reports({ period: 'none' }).then((body) => setSchedule(body.schedule)).catch(() => {})
  }, [])

  async function changeSchedule(value) {
    setSchedule(value)
    try {
      await api.setSchedule(value)
    } catch (problem) {
      setMessage(problem.message)
    }
  }

  const liveAllowed = !config || config.modes.includes('live')

  async function reset() {
    setMessage('')
    try {
      await api.reset()
      crew.clear()
      await refresh()
      setConfirming(false)
      setMessage('The sample factory is back to its starting story.')
    } catch (problem) {
      setMessage(problem.message)
    }
  }

  return (
    <div className="settings">
      <section className="card">
        <h3>Profile</h3>
        <div className="profile">
          <Avatar text={me.name || 'Guest'} size="lg" />
          <div>
            <strong>{me.name || 'Guest'}</strong>
            <p className="muted small">{me.email || 'Sign-in is switched off on this computer.'}</p>
          </div>
        </div>
      </section>

      <section className="card">
        <h3>How the agents think</h3>
        <p className="muted small">Used for running the crew and for chatting with agents.</p>
        <div className="segmented" role="radiogroup" aria-label="AI mode">
          <button role="radio" aria-checked={settings.mode === 'practice'}
            className={settings.mode === 'practice' ? 'on' : ''}
            onClick={() => updateSettings({ mode: 'practice' })}>
            Practice
          </button>
          <button role="radio" aria-checked={settings.mode === 'live'} disabled={!liveAllowed}
            className={settings.mode === 'live' ? 'on' : ''}
            onClick={() => updateSettings({ mode: 'live' })}>
            Live AI
          </button>
        </div>
        <p className="muted small hint">
          {settings.mode === 'live'
            ? 'Real Gemini agents. About a minute per crew run, using the free daily quota.'
            : 'Instant and free. Scripted words; real data, calculations and approvals.'}
          {!liveAllowed && ' Live AI isn’t available on this site.'}
        </p>
      </section>

      <section className="card">
        <h3>Manager's automatic report</h3>
        <p className="muted small">The Manager gathers every agent's data and writes this report on its own.</p>
        <div className="segmented" role="radiogroup" aria-label="Automatic report">
          {[['weekly', 'Weekly'], ['monthly', 'Monthly'], ['yearly', 'Yearly']].map(([value, label]) => (
            <button key={value} role="radio" aria-checked={schedule === value}
              className={schedule === value ? 'on' : ''} onClick={() => changeSchedule(value)}>
              {label}
            </button>
          ))}
        </div>
      </section>

      <section className="card">
        <h3>Appearance</h3>
        <div className="segmented" role="radiogroup" aria-label="Theme">
          {[['system', 'Match system'], ['light', 'Light'], ['dark', 'Dark']].map(([value, label]) => (
            <button key={value} role="radio" aria-checked={settings.theme === value}
              className={settings.theme === value ? 'on' : ''} onClick={() => updateSettings({ theme: value })}>
              {label}
            </button>
          ))}
        </div>
      </section>

      <section className="card danger">
        <h3>Sample factory</h3>
        <p className="muted small">
          Put every stock level, order and decision back to the starting story. Accounts aren't affected.
        </p>
        {confirming ? (
          <div className="actions">
            <button className="danger-button" onClick={reset}>Yes, reset the factory</button>
            <button onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        ) : (
          <button onClick={() => setConfirming(true)}>Reset sample factory…</button>
        )}
        {message && <p className="note small" role="status">{message}</p>}
      </section>

      <section className="card">
        <h3>About</h3>
        <p className="small">
          <strong>Agentic Supply Chain Crew</strong>. A portfolio project: six AI agents and a manager that
          find supply problems, compare fixes, and act only with a person's approval. All data is made up.
        </p>
        <p className="small muted">
          Built on <a href="https://github.com/ma731/titan-operations-sentinel" target="_blank" rel="noreferrer">Titan Operations Sentinel</a> (MIT).
          Source: <a href="https://github.com/meghnavinod144/agentic-supply-chain-crew" target="_blank" rel="noreferrer">github.com/meghnavinod144/agentic-supply-chain-crew</a>
        </p>
      </section>
    </div>
  )
}
