import { useCallback, useEffect, useState } from 'react'
import { api, remember } from './api.js'
import { CREW, STATUS_TEXT, crewStatus, findEvent, rupees } from './crew.js'

const POLL_MS = 1500

export default function App() {
  const [me, setMe] = useState(null)

  const checkMe = useCallback(() => {
    api.me().then(setMe).catch(() => setMe({ sign_in_required: false, name: null }))
  }, [])

  useEffect(() => {
    checkMe()
    window.addEventListener('signed-out', checkMe)
    return () => window.removeEventListener('signed-out', checkMe)
  }, [checkMe])

  if (!me) return <p className="page muted">Loading…</p>
  if (me.sign_in_required && !me.name) return <SignIn onSignedIn={checkMe} />
  return <ControlRoom me={me} onSignOut={async () => { await api.logout(); checkMe() }} />
}

const HIGHLIGHTS = [
  ['Six AI agents', 'Supplier, inventory, production, logistics, quality and risk work as one crew.'],
  ['You stay in control', 'Nothing changes in the factory until you approve it.'],
  ['Every step recorded', 'Each decision is checked in the database and kept in an audit log.'],
]

function SignIn({ onSignedIn }) {
  const [mode, setMode] = useState('signin')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const creating = mode === 'signup'

  function switchTo(next) {
    setMode(next)
    setMessage('')
  }

  async function submit(event) {
    event.preventDefault()
    if (creating && name.trim().length < 2) return setMessage('Enter your name.')
    if (!email.includes('@')) return setMessage('Enter your email address.')
    if (creating && password.length < 10) {
      return setMessage('Use at least 10 characters for your password.')
    }
    if (!password) return setMessage('Enter your password.')
    setSending(true)
    setMessage('')
    try {
      if (creating) await api.signup(name.trim(), email.trim(), password)
      else await api.login(email.trim(), password)
      onSignedIn()
    } catch (problem) {
      setMessage(problem.message)
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="auth">
      <section className="auth-brand" aria-label="About this app">
        <div className="logo" aria-hidden="true">◆</div>
        <h1>Agentic Supply Chain Crew</h1>
        <p className="lead">
          AI agents that find factory supply problems, compare the fixes, and act once you approve.
        </p>
        <ul>
          {HIGHLIGHTS.map(([title, text]) => (
            <li key={title}>
              <strong>{title}</strong>
              <span>{text}</span>
            </li>
          ))}
        </ul>
        <p className="small fine-print">A portfolio project. All factory data is made up.</p>
      </section>

      <form className="auth-form" onSubmit={submit} noValidate>
        <div className="tabs" role="tablist" aria-label="Sign in or create an account">
          <button type="button" role="tab" aria-selected={!creating}
            className={!creating ? 'tab on' : 'tab'} onClick={() => switchTo('signin')}>
            Sign in
          </button>
          <button type="button" role="tab" aria-selected={creating}
            className={creating ? 'tab on' : 'tab'} onClick={() => switchTo('signup')}>
            Create account
          </button>
        </div>

        <h2>{creating ? 'Create your account' : 'Welcome back'}</h2>
        <p className="muted small">
          {creating ? 'It takes a few seconds.' : 'Sign in to open the control room.'}
        </p>

        {creating && (
          <label className="field">
            Full name
            <input value={name} onChange={(e) => setName(e.target.value)}
              autoComplete="name" placeholder="Priya Rao" />
          </label>
        )}
        <label className="field">
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
            autoComplete="email" placeholder="you@example.com" />
        </label>
        <label className="field">
          Password
          <div className="password">
            <input type={showPassword ? 'text' : 'password'} value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={creating ? 'new-password' : 'current-password'} />
            <button type="button" className="link" onClick={() => setShowPassword(!showPassword)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}>
              {showPassword ? 'Hide' : 'Show'}
            </button>
          </div>
          {creating && <span className="muted small">At least 10 characters.</span>}
        </label>

        {message && <p className="alert" role="alert">{message}</p>}
        <button className="primary wide" type="submit" disabled={sending}>
          {sending ? 'Please wait…' : creating ? 'Create account' : 'Sign in'}
        </button>

        <p className="muted small center">
          {creating ? 'Already have an account? ' : 'New here? '}
          <button type="button" className="link" onClick={() => switchTo(creating ? 'signin' : 'signup')}>
            {creating ? 'Sign in' : 'Create an account'}
          </button>
        </p>
      </form>
    </div>
  )
}

function ControlRoom({ me, onSignOut }) {
  const [overview, setOverview] = useState(null)
  const [audit, setAudit] = useState([])
  const [runId, setRunId] = useState(() => remember.get('controlRoom.runId'))
  const [run, setRun] = useState(null)
  const [mode, setMode] = useState('practice')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [publicDemo, setPublicDemo] = useState(false)

  useEffect(() => {
    api.config().then((settings) => setPublicDemo(settings.public_demo)).catch(() => {})
  }, [])

  const refresh = useCallback(async () => {
    try {
      const [facts, log] = await Promise.all([api.overview(), api.audit()])
      setOverview(facts)
      setAudit(log)
    } catch (problem) {
      setError(`Can't reach the control room server. ${problem.message}`)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  // While the crew works, ask the server for progress every 1.5 seconds.
  useEffect(() => {
    if (!runId) return undefined
    let stopped = false
    let timer
    const check = async () => {
      try {
        const latest = await api.run(runId)
        if (stopped) return
        setRun(latest)
        if (latest.working) timer = setTimeout(check, POLL_MS)
        else refresh()
      } catch (problem) {
        if (!stopped) {
          setRun(null)
          setRunId(null)
          remember.set('controlRoom.runId', null)
        }
      }
    }
    check()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [runId, refresh])

  async function startCrew() {
    setError('')
    setBusy(true)
    try {
      const started = await api.startRun(mode)
      setRun(null)
      setRunId(started.run_id)
      remember.set('controlRoom.runId', started.run_id)
    } catch (problem) {
      setError(problem.message)
    } finally {
      setBusy(false)
    }
  }

  async function resetFactory() {
    setError('')
    try {
      await api.reset()
      setRun(null)
      setRunId(null)
      remember.set('controlRoom.runId', null)
      await refresh()
    } catch (problem) {
      setError(problem.message)
    }
  }

  async function reloadRun() {
    if (runId) setRun(await api.run(runId))
    await refresh()
  }

  const working = Boolean(run?.working)

  return (
    <div className="page">
      <header className="topbar">
        <div>
          <h1>Agentic Supply Chain Crew</h1>
          <p className="muted">
            Sample factory, all names and figures made up · factory date {overview?.today ?? '…'}
          </p>
        </div>
        <div className="controls">
          {me.name && (
            <span className="muted small">
              Signed in as <strong>{me.name}</strong>{' '}
              <button className="link" onClick={onSignOut}>Sign out</button>
            </span>
          )}
          <div className="modes" role="radiogroup" aria-label="How the crew thinks">
            <button
              role="radio"
              aria-checked={mode === 'practice'}
              className={mode === 'practice' ? 'mode on' : 'mode'}
              onClick={() => setMode('practice')}
            >
              Practice (no AI)
            </button>
            {!publicDemo && (
              <button
                role="radio"
                aria-checked={mode === 'live'}
                className={mode === 'live' ? 'mode on' : 'mode'}
                onClick={() => setMode('live')}
              >
                Live AI
              </button>
            )}
          </div>
          <button className="primary" onClick={startCrew} disabled={busy || working}>
            {working ? 'Crew is working…' : 'Run the crew'}
          </button>
          <button onClick={resetFactory} disabled={working}>
            Reset sample factory
          </button>
        </div>
      </header>

      {publicDemo && (
        <p className="note">
          Public demo: Practice mode only. The agents' reports are scripted, while the database,
          calculations, approval and checks are real. The live AI version runs locally.
        </p>
      )}
      {mode === 'live' && !working && (
        <p className="note">Live AI uses your free Gemini requests and takes about a minute.</p>
      )}
      {error && <p className="alert" role="alert">{error}</p>}

      <Overview overview={overview} />

      <div className="columns">
        <section className="panel">
          <h2>The crew</h2>
          <CrewBoard run={run} />
          <RunStatus run={run} />
          <Conversation run={run} />
        </section>

        <div className="side">
          {run?.approval && (
            <ApprovalCard key={run.run_id} run={run} onDecided={reloadRun} signedIn={me.name} />
          )}
          {run && !run.approval && run.execution && <Outcome run={run} onChecked={refresh} />}
          <OtherProblems overview={overview} />
          <AuditLog entries={audit} />
        </div>
      </div>
    </div>
  )
}

function Overview({ overview }) {
  if (!overview) return <p className="muted">Loading the factory…</p>
  const open = overview.disruptions.filter((d) => d.status !== 'RESOLVED').length
  const tiles = [
    ['Late supplier orders', overview.late_orders.length],
    ['Open problems', open],
    ['Machines down', overview.machines_down.length],
    ['Shipments delayed', overview.shipments.filter((s) => s.status === 'DELAYED').length],
    ['Quality alerts', overview.quality.filter((q) => q.above_limit).length],
    ['Low stock items', overview.low_stock.length],
  ]
  return (
    <>
      <div className="tiles">
        {tiles.map(([label, value]) => (
          <div className="tile" key={label}>
            <span className="muted">{label}</span>
            <strong className={value ? 'count warn' : 'count'}>{value}</strong>
          </div>
        ))}
      </div>
      <SteelStock steel={overview.steel} />
    </>
  )
}

function SteelStock({ steel }) {
  const most = Math.max(...steel.map((s) => s.qty), 1)
  return (
    <section className="panel compact">
      <h2>Steel sheet stock</h2>
      {steel.map((s) => (
        <div className="bar-row" key={s.warehouse_id}>
          <span>{s.city}</span>
          <div className="bar">
            <div style={{ width: `${(s.qty / most) * 100}%` }} />
          </div>
          <strong>{s.qty}</strong>
        </div>
      ))}
    </section>
  )
}

function CrewBoard({ run }) {
  const status = crewStatus(run)
  const labels = { waiting: 'Waiting', working: 'Working…', done: 'Done', failed: 'Failed' }
  return (
    <div className="crew">
      <div className={`member manager ${run?.working ? 'working' : ''}`}>
        <strong>Manager</strong>
        <span className="muted">Coordinates the crew and recommends</span>
      </div>
      {CREW.map((member) => (
        <div className={`member ${status[member.id]}`} key={member.id}>
          <strong>{member.name}</strong>
          <span className="muted">{member.job}</span>
          <span className="state">{labels[status[member.id]]}</span>
        </div>
      ))}
    </div>
  )
}

function RunStatus({ run }) {
  if (!run) {
    return <p className="muted">Press “Run the crew” to look for supply problems.</p>
  }
  const detected = findEvent(run, 'detected')?.disruption
  return (
    <div className="status">
      <span className={`badge ${run.status}`}>{STATUS_TEXT[run.status] ?? run.status}</span>
      {run.mode === 'practice' && <span className="badge practice">Practice mode</span>}
      {run.error && <p className="alert">The run stopped: {run.error}</p>}
      {detected && (
        <p>
          <strong>{detected.supplier_name}</strong> order {detected.reference} is{' '}
          {detected.days_late} days late. {detected.warehouse_id} is{' '}
          <strong>{detected.shortage_qty} short</strong> of {detected.material_id}, needed by{' '}
          {detected.need_by}. Customer orders at risk: {detected.customers_at_risk.join(', ')}.
        </p>
      )}
    </div>
  )
}

function Conversation({ run }) {
  if (!run) return null
  const lines = run.events.filter((e) =>
    ['route', 'agent_report', 'agent_failed'].includes(e.type),
  )
  return (
    <ol className="feed">
      {lines.map((event, index) => {
        if (event.type === 'route') {
          if (event.to === 'plan') return null
          const how = {
            ai: "Manager's AI chose",
            practice: 'Practice mode chose (no AI)',
            rule: 'Rule',
            rule_fallback: 'Rule (AI unusable)',
          }
          return (
            <li className="route" key={index}>
              Next: <strong>{event.to}</strong>{' '}
              <span className="muted">
                · {how[event.source] ?? event.source}
                {event.allowed?.length > 1 ? ` from ${event.allowed.join(', ')}` : ''}
              </span>
            </li>
          )
        }
        if (event.type === 'agent_failed') {
          return (
            <li className="report failed" key={index}>
              <strong>{event.agent}</strong> failed ({event.error}). Its input is missing.
            </li>
          )
        }
        return <Report key={index} event={event} />
      })}
    </ol>
  )
}

function Report({ event }) {
  const tools = event.tool_calls.map((call) => call.tool)
  return (
    <li className="report">
      <details open={event.agent === 'risk'}>
        <summary>
          <strong>{event.agent}</strong> report
          {tools.length > 0 && <span className="muted"> · used {tools.join(', ')}</span>}
        </summary>
        <div className="report-text">
          {event.report.split('\n').map((line, index) => (
            <p key={index} className={line.startsWith('FOLLOWUP') ? 'question' : ''}>
              <Bold text={line} />
            </p>
          ))}
        </div>
      </details>
    </li>
  )
}

// Shows **text** in bold without ever treating report text as HTML.
function Bold({ text }) {
  return text.split('**').map((part, index) =>
    index % 2 ? <strong key={index}>{part}</strong> : <span key={index}>{part}</span>,
  )
}

function ApprovalCard({ run, onDecided, signedIn }) {
  const card = run.approval
  const [choice, setChoice] = useState(card.recommendation.option_id)
  const [name, setName] = useState(() => signedIn ?? remember.get('controlRoom.approver') ?? '')
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const source = {
    ai: "Manager's AI",
    rule_fallback: 'Rule (the AI answer was unusable)',
    practice: 'Practice mode, no AI',
  }

  async function send(decision) {
    if (!name.trim()) {
      setMessage('Enter your name first.')
      return
    }
    setSending(true)
    setMessage('')
    remember.set('controlRoom.approver', name.trim())
    try {
      await api.decide(run.run_id, { decision, approver: name.trim(), option_id: choice })
      await onDecided()
    } catch (problem) {
      setMessage(problem.message)
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="panel approval" aria-label="Your approval is needed">
      <h2>Your decision is needed</h2>
      <p className="muted">Nothing changes until you decide. This run is saved, so it survives a restart.</p>
      <div className="recommendation">
        <span className="muted">Recommended by {source[card.recommendation.source]}</span>
        <p>{card.recommendation.reason}</p>
        <p>
          Risk agent's verdict: <span className={`badge ${card.risk_verdict}`}>{card.risk_verdict}</span>
        </p>
        {card.failed_agents.length > 0 && (
          <p className="alert">Missing input from: {card.failed_agents.join(', ')}</p>
        )}
      </div>

      <fieldset className="options">
        <legend>Options</legend>
        {card.options.map((option) => (
          <label
            key={option.id}
            className={`option ${option.feasible ? '' : 'blocked'} ${choice === option.id ? 'chosen' : ''}`}
          >
            <input
              type="radio"
              name="option"
              value={option.id}
              disabled={!option.feasible}
              checked={choice === option.id}
              onChange={() => setChoice(option.id)}
            />
            <div>
              <div className="option-head">
                <strong>{option.label}</strong>
                {option.id === card.recommendation.option_id && <span className="badge PROCEED">Recommended</span>}
                <span>{rupees(option.immediate_cost_inr)}</span>
              </div>
              <p className="muted">
                Arrives {option.arrival_date}
                {option.customer_impact?.map((c) => (
                  <span key={c.sales_order_id}>
                    {' '}
                    · {c.customer_name} receives {c.delivery_date}
                    {c.days_late ? ` (${c.days_late} day late)` : ' (on time)'}
                  </span>
                ))}
              </p>
              <p className="muted small">{option.side_effect}</p>
              {[...option.problems, ...option.risk_flags].map((flag) => (
                <p className={option.problems.includes(flag) ? 'flag problem' : 'flag'} key={flag}>
                  {flag}
                </p>
              ))}
            </div>
          </label>
        ))}
      </fieldset>

      {signedIn ? (
        <p className="muted">Deciding as <strong>{signedIn}</strong>. Your name goes in the audit log.</p>
      ) : (
        <label className="name">
          Your name
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Priya Rao" />
        </label>
      )}
      {message && <p className="alert" role="alert">{message}</p>}
      <div className="actions">
        <button className="primary" disabled={sending} onClick={() => send('approve')}>
          Approve selected option
        </button>
        <button disabled={sending} onClick={() => send('reject')}>
          Reject
        </button>
      </div>
    </section>
  )
}

function Outcome({ run, onChecked }) {
  const detected = findEvent(run, 'detected')?.disruption
  const [date, setDate] = useState(run.execution?.arrival_date ?? '')
  const [result, setResult] = useState(null)
  const [message, setMessage] = useState('')

  async function check() {
    setMessage('')
    try {
      setResult(await api.monitor(detected.id, date))
      await onChecked()
    } catch (problem) {
      setMessage(problem.message)
    }
  }

  return (
    <section className="panel">
      <h2>Outcome</h2>
      <span className={`badge ${run.status}`}>{STATUS_TEXT[run.status] ?? run.status}</span>
      {run.execution?.done ? (
        <>
          <p>
            Done: <strong>{run.execution.option_id}</strong>, record {run.execution.ref}, approved
            by {run.execution.approver}. Due {run.execution.arrival_date}.
          </p>
          <p className="muted">
            Checked in the database: record found {run.verification?.record_found ? 'yes' : 'no'},
            shortage now {run.verification?.shortage_now}.
          </p>
          <div className="actions">
            <input type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Factory date to check" />
            <button onClick={check}>Check progress on this date</button>
          </div>
          {result && (
            <p>
              <span className={`badge ${result.status}`}>{result.status}</span> {result.detail}
            </p>
          )}
          {message && <p className="alert">{message}</p>}
        </>
      ) : (
        <p>{run.execution?.problem || 'Nothing was changed.'}</p>
      )}
    </section>
  )
}

function OtherProblems({ overview }) {
  if (!overview) return null
  const items = [
    ...overview.machines_down.map((m) => `${m.machine_name} is down, so ${m.id} is blocked`),
    ...overview.shipments
      .filter((s) => s.status === 'DELAYED' || s.damaged_qty)
      .map((s) => `Shipment ${s.id} to ${s.customer_name} is ${s.status.toLowerCase()}, ${s.damaged_qty} damaged`),
    ...overview.quality
      .filter((q) => q.above_limit)
      .map((q) => `${q.production_order_id} reject rate is ${Math.round(q.reject_rate * 100)}%`),
    ...overview.expiring.map((l) => `${l.material_name} lot ${l.lot_code} expires ${l.expiry_date}`),
    ...overview.low_stock.map((m) => `${m.name} is low: ${m.total_stock} of ${m.reorder_point}`),
  ]
  return (
    <section className="panel compact">
      <h2>Other things to watch</h2>
      <p className="muted small">Reported by the crew, not acted on yet.</p>
      <ul className="plain">
        {items.map((item) => <li key={item}>{item}</li>)}
      </ul>
    </section>
  )
}

function AuditLog({ entries }) {
  return (
    <section className="panel compact">
      <h2>Audit log</h2>
      {entries.length === 0 ? (
        <p className="muted">Nothing recorded yet.</p>
      ) : (
        <table>
          <thead>
            <tr><th>Date</th><th>Who</th><th>What</th><th>About</th></tr>
          </thead>
          <tbody>
            {entries.slice(0, 10).map((entry) => (
              <tr key={entry.id}>
                <td>{entry.at_date}</td>
                <td>{entry.actor}</td>
                <td>{entry.action.replaceAll('_', ' ').toLowerCase()}</td>
                <td>{entry.reference}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
