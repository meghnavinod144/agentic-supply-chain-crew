import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { CREW, STATUS_TEXT, crewStatus, findEvent } from '../crew.js'
import { Avatar, Badge, EmptyState, Icon, KIND_LABEL, ProblemSummary, RichText, niceDate, rupees } from '../ui.jsx'

const STEPS = ['Detect', 'Investigate', 'Decide', 'Act']

function stepOf(run) {
  if (!run) return -1
  if (run.execution) return 3
  if (run.approval) return 2
  if (findEvent(run, 'detected')) return 1
  return 0
}

export default function Operations({ me, settings, crew, refresh, go }) {
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const run = crew.run
  const step = stepOf(run)
  const detected = findEvent(run, 'detected')?.disruption

  const [problems, setProblems] = useState(null)

  useEffect(() => {
    if (!run?.working) api.problems().then(setProblems).catch(() => setProblems([]))
  }, [run?.working, run?.status])

  async function start(focus) {
    setError('')
    setStarting(true)
    try {
      await crew.start(focus)
    } catch (problem) {
      setError(problem.message)
    } finally {
      setStarting(false)
    }
  }

  return (
    <div className="stack">
      <section className="card run-bar">
        <ol className="stepper" aria-label="Progress">
          {STEPS.map((label, index) => (
            <li key={label} className={index < step || (index === step && run?.execution) ? 'done'
              : index === step ? 'current' : ''}>
              <span className="step-number">{index < step ? <Icon name="check" size={14} /> : index + 1}</span>
              {label}
            </li>
          ))}
        </ol>
        <div className="run-actions">
          {run && <Badge tone={run.approval ? 'warn' : run.status === 'RESOLVED' || run.execution?.done ? 'good' : 'info'}>
            {STATUS_TEXT[run.status] ?? run.status}
          </Badge>}
          {run && (
            <button className="primary" onClick={start} disabled={starting || run.working}>
              <Icon name="play" /> {run.working ? 'Crew is working…' : 'Run again'}
            </button>
          )}
        </div>
      </section>
      {settings.mode === 'live' && !run?.working && (
        <p className="note small">Live AI uses your free Gemini requests and takes about a minute.</p>
      )}
      {error && <p className="alert" role="alert">{error}</p>}
      {run?.error && <p className="alert">The run stopped: {run.error}</p>}

      {!run?.working && (!run || !run.approval) && (
        <section className="card">
          <div className="card-head">
            <div>
              <h3>Open problems</h3>
              <p className="muted small">Choose a problem for the crew. Nothing changes until you approve.</p>
            </div>
          </div>
          {problems === null ? <p className="muted">Looking for problems…</p> : problems.length === 0 ? (
            <EmptyState title="No open problems" text="The crew found nothing to fix right now." />
          ) : (
            <div className="problem-list">
              {problems.map((problem) => (
                <div className="problem-row" key={problem.id}>
                  <div>
                    <Badge tone={problem.kind === 'MACHINE_DOWN' ? 'bad' : 'warn'}>{KIND_LABEL[problem.kind]}</Badge>
                    <strong className="block">{problem.title}</strong>
                    <small className="muted">
                      {problem.id} · {problem.kind === 'MACHINE_DOWN' ? 'due' : 'needed by'} {niceDate(problem.need_by)}
                      {problem.customers_at_risk.length > 0 && ` · customer ${problem.customers_at_risk.join(', ')}`}
                    </small>
                  </div>
                  <button className="primary" onClick={() => start(problem.id)} disabled={starting}>
                    <Icon name="play" /> Run the crew on this
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {run && (
        <div className="ops-grid">
          <div className="stack">
            {detected && (
              <section className="card problem">
                <span className="eyebrow">Problem the crew is working on · {KIND_LABEL[detected.kind]}</span>
                <ProblemSummary problem={detected} />
              </section>
            )}
            <CrewProgress run={run} />
          </div>
          <div className="stack ops-side">
            {run.approval && <Decision run={run} me={me} onDecided={crew.reload} />}
            {!run.approval && run.execution && <Outcome run={run} detected={detected} onChecked={refresh} />}
            {!run.approval && !run.execution && !run.working && run.status === 'ESCALATED' && (
              <section className="card">
                <h3>Handed to a person</h3>
                <p className="muted">No workable option was found, or the Risk agent asked for a review. Nothing was changed.</p>
              </section>
            )}
            {run.mode === 'practice' && (
              <p className="note small">
                Practice mode: the agents' reports are scripted. The database, calculations, approval and checks are real.
              </p>
            )}
            <button className="link-button" onClick={() => go('agents')}>
              Ask an agent about this <Icon name="arrow" size={14} />
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

function CrewProgress({ run }) {
  const status = crewStatus(run)
  const reports = Object.fromEntries(
    run.events.filter((e) => e.type === 'agent_report').map((e) => [e.agent, e]),
  )
  const routes = Object.fromEntries(
    run.events.filter((e) => e.type === 'route').map((e) => [e.to, e]),
  )
  const how = { ai: "Manager's AI chose", practice: 'Practice mode chose', rule: 'Rule', rule_fallback: 'Rule (AI unusable)' }
  const labels = { waiting: 'Waiting', working: 'Working…', done: 'Done', failed: 'Failed' }
  // Show the crew in the order they worked; those still waiting come after.
  const order = (id) => {
    const index = run.visited.indexOf(id)
    return index === -1 ? 100 + CREW.findIndex((m) => m.id === id) : index
  }

  return (
    <section className="card">
      <div className="card-head">
        <h3>The crew</h3>
        <span className="muted small">{run.visited.length} of {CREW.length} reported</span>
      </div>
      <ol className="crew-progress">
        {[...CREW].sort((a, b) => order(a.id) - order(b.id)).map((member) => {
          const report = reports[member.id]
          const route = routes[member.id]
          return (
            <li key={member.id} className={status[member.id]}>
              <details open={member.id === 'risk' && Boolean(report)}>
                <summary>
                  <Avatar text={member.name} size="sm" />
                  <span className="who">
                    <strong>{member.name}</strong>
                    <small className="muted">
                      {route ? `${how[route.source] ?? route.source}` : member.job}
                    </small>
                  </span>
                  <span className={`state ${status[member.id]}`}>{labels[status[member.id]]}</span>
                </summary>
                {report && (
                  <div className="report">
                    {report.tool_calls.length > 0 && (
                      <p className="muted small">Used: {report.tool_calls.map((call) => call.tool).join(', ')}</p>
                    )}
                    <RichText text={report.report} />
                  </div>
                )}
              </details>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function Decision({ run, me, onDecided }) {
  const card = run.approval
  const [choice, setChoice] = useState(card.recommendation.option_id)
  const [name, setName] = useState('')
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const signedIn = me.name
  const source = { ai: "the Manager's AI", rule_fallback: 'the rule (AI answer unusable)', practice: 'Practice mode' }
  const verdictTone = { PROCEED: 'good', CAUTION: 'warn', HALT: 'bad' }

  async function send(decision) {
    const approver = signedIn || name.trim()
    if (!approver) {
      setMessage('Enter your name first.')
      return
    }
    setSending(true)
    setMessage('')
    try {
      await api.decide(run.run_id, { decision, approver, option_id: choice })
      await onDecided()
    } catch (problem) {
      setMessage(problem.message)
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="card decision" aria-label="Your decision is needed">
      <span className="eyebrow">Your decision is needed</span>
      <h3>Choose how to fix it</h3>
      <div className="recommendation">
        <div className="card-head">
          <span className="muted small">Recommended by {source[card.recommendation.source] ?? card.recommendation.source}</span>
          <Badge tone={verdictTone[card.risk_verdict] ?? 'warn'}>Risk: {card.risk_verdict}</Badge>
        </div>
        <p>{card.recommendation.reason}</p>
        {card.failed_agents.length > 0 && (
          <p className="alert small">Missing input from: {card.failed_agents.join(', ')}</p>
        )}
      </div>

      <fieldset className="options">
        <legend className="sr-only">Options</legend>
        {card.options.map((option) => (
          <label key={option.id} className={`option ${option.feasible ? '' : 'blocked'} ${choice === option.id ? 'chosen' : ''}`}>
            <input type="radio" name="option" value={option.id} disabled={!option.feasible}
              checked={choice === option.id} onChange={() => setChoice(option.id)} />
            <div>
              <div className="option-head">
                <strong>{option.label}</strong>
                {option.id === card.recommendation.option_id && <Badge tone="good">Recommended</Badge>}
                <span className="price">{rupees(option.immediate_cost_inr)}</span>
              </div>
              <p className="muted small">
                {option.arrival_date ? `${['MOVE', 'REPAIR'].includes(option.kind) ? 'Finished by' : 'Arrives'} ${niceDate(option.arrival_date)}` : 'No date'}
                {option.customer_impact?.map((c) => (
                  <span key={c.sales_order_id}> · {c.customer_name}: {c.days_late ? `${c.days_late} day late` : 'on time'}</span>
                ))}
              </p>
              {[...option.problems, ...option.risk_flags].map((flag) => (
                <p key={flag} className={option.problems.includes(flag) ? 'flag problem' : 'flag'}>{flag}</p>
              ))}
            </div>
          </label>
        ))}
      </fieldset>

      {signedIn ? (
        <p className="muted small">Deciding as <strong>{signedIn}</strong>. Your name goes in the activity log.</p>
      ) : (
        <label className="field">
          Your name
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Priya Rao" />
        </label>
      )}
      {message && <p className="alert small" role="alert">{message}</p>}
      <div className="actions">
        <button className="primary" disabled={sending} onClick={() => send('approve')}>
          <Icon name="check" /> Approve selected
        </button>
        <button disabled={sending} onClick={() => send('reject')}>Reject</button>
      </div>
      <p className="muted small">Nothing changes until you decide. This run is saved, so it survives a restart.</p>
    </section>
  )
}

function Outcome({ run, detected, onChecked }) {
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

  if (!run.execution?.done) {
    return (
      <section className="card">
        <h3>No change made</h3>
        <p className="muted">{run.execution?.problem || 'The decision was rejected, so nothing changed.'}</p>
      </section>
    )
  }
  return (
    <section className="card">
      <span className="eyebrow">Done</span>
      <h3>{(findEvent(run, 'recommendation')?.options ?? []).find((o) => o.id === run.execution.option_id)?.label ?? run.execution.option_id}</h3>
      <div className="facts">
        <span><strong>{run.execution.ref}</strong><small>record</small></span>
        <span><strong>{run.execution.approver}</strong><small>approved by</small></span>
        <span><strong>{niceDate(run.execution.arrival_date)}</strong><small>due by</small></span>
        {run.verification?.shortage_now != null && (
          <span><strong>{run.verification.shortage_now}</strong><small>shortage now</small></span>
        )}
      </div>
      <p className="muted small">
        Checked in the database: record {run.verification?.record_found ? 'found' : 'not found'}.
      </p>
      <div className="actions">
        <input type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Factory date to check" />
        <button onClick={check}><Icon name="refresh" /> Check progress</button>
      </div>
      {result && (
        <p><Badge tone={result.status === 'RESOLVED' ? 'good' : 'warn'}>{result.status}</Badge> {result.detail}</p>
      )}
      {message && <p className="alert small">{message}</p>}
    </section>
  )
}
