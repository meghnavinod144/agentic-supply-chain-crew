import { CREW, STATUS_TEXT } from '../crew.js'
import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { Avatar, Badge, Icon, KIND_LABEL, niceDate } from '../ui.jsx'

function greeting() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export default function Home({ me, overview, audit, crew, go }) {
  const [problems, setProblems] = useState([])

  useEffect(() => {
    api.problems().then(setProblems).catch(() => {})
  }, [overview])

  if (!overview) return <p className="muted">Loading the factory…</p>
  const firstName = (me.name || '').split(' ')[0]
  const open = overview.disruptions.filter((d) => d.status !== 'RESOLVED')
  const tiles = [
    { label: 'Late supplier orders', value: overview.late_orders.length, page: 'factory' },
    { label: 'Open problems', value: open.length, page: 'operations' },
    { label: 'Machines down', value: overview.machines_down.length, page: 'factory' },
    { label: 'Delayed shipments', value: overview.shipments.filter((s) => s.status === 'DELAYED').length, page: 'factory' },
    { label: 'Quality alerts', value: overview.quality.filter((q) => q.above_limit).length, page: 'factory' },
    { label: 'Low stock items', value: overview.low_stock.length, page: 'factory' },
  ]
  const alerts = [
    ...overview.machines_down.map((m) => ({ text: `${m.machine_name} is down, so ${m.id} is blocked`, tone: 'bad' })),
    ...overview.shipments.filter((s) => s.status === 'DELAYED' || s.damaged_qty)
      .map((s) => ({ text: `Shipment ${s.id} to ${s.customer_name} is ${s.status.toLowerCase()}${s.damaged_qty ? `, ${s.damaged_qty} damaged` : ''}`, tone: 'warn' })),
    ...overview.quality.filter((q) => q.above_limit)
      .map((q) => ({ text: `${q.production_order_id} has ${Math.round(q.reject_rate * 100)}% rejects`, tone: 'warn' })),
    ...overview.expiring.map((l) => ({ text: `${l.material_name} lot ${l.lot_code} expires ${niceDate(l.expiry_date)}`, tone: 'warn' })),
    ...overview.low_stock.map((m) => ({ text: `${m.name} is low: ${m.total_stock} of ${m.reorder_point}`, tone: 'info' })),
  ]
  const run = crew.run

  return (
    <div className="stack">
      <section className="hero card">
        <div>
          <h2>{greeting()}{firstName ? `, ${firstName}` : ''}</h2>
          <p className="muted">
            Here's your factory today. Your AI crew watches suppliers, stock, production,
            deliveries, quality and risk, and asks you before anything changes.
          </p>
        </div>
        <div className="hero-actions">
          <button className="primary" onClick={() => go('operations')}>
            <Icon name="play" /> Run the crew
          </button>
          <button onClick={() => go('agents')}>
            <Icon name="chat" /> Ask an agent
          </button>
        </div>
      </section>

      <div className="section-title">
        <h3>Your AI crew</h3>
        <a className="link-button" href="#/agents">Chat with the crew <Icon name="arrow" size={14} /></a>
      </div>
      <section className="crew-strip" aria-label="Your AI crew">
        {[{ id: 'manager', name: 'Manager', job: 'Coordinates the crew' }, ...CREW].map((member) => (
          <a key={member.id} className="crew-card" href={`#/agents?${member.id}`}
            title={`Chat with ${member.name}`}>
            <Avatar text={member.name} tone={member.id === 'manager' ? 'navy' : 'blue'} />
            <strong>{member.name}</strong>
            <small className="muted">{member.job}</small>
            <span className="state-dot">● Ready</span>
          </a>
        ))}
      </section>

      <section className="tiles" aria-label="Key numbers">
        {tiles.map((tile) => (
          <button key={tile.label} className="tile" onClick={() => go(tile.page)}>
            <span className="muted small">{tile.label}</span>
            <strong className={tile.value ? 'count warn' : 'count'}>{tile.value}</strong>
          </button>
        ))}
      </section>

      <div className="grid-2">
        <section className="card">
          <div className="card-head">
            <h3>Open problems</h3>
            {run && <Badge tone={run.approval ? 'warn' : 'info'}>{STATUS_TEXT[run.status] ?? run.status}</Badge>}
          </div>
          {problems.length ? (
            <>
              <ul className="problem-mini">
                {problems.map((problem) => (
                  <li key={problem.id}>
                    <Badge tone={problem.kind === 'MACHINE_DOWN' ? 'bad' : 'warn'}>{KIND_LABEL[problem.kind]}</Badge>
                    <span>{problem.title}</span>
                  </li>
                ))}
              </ul>
              <button className="primary" onClick={() => go('operations')}>
                {run?.approval ? 'Review the decision' : 'Choose one for the crew'} <Icon name="arrow" />
              </button>
            </>
          ) : (
            <p className="muted">No open problems. Nothing needs the crew right now.</p>
          )}
        </section>

        <section className="card">
          <div className="card-head">
            <h3>Things to watch</h3>
            <span className="muted small">{alerts.length} items</span>
          </div>
          <ul className="alerts">
            {alerts.map((alert) => (
              <li key={alert.text}>
                <span className={`pip ${alert.tone}`} aria-hidden="true" />
                {alert.text}
              </li>
            ))}
          </ul>
        </section>
      </div>

      <div>
        <section className="card">
          <div className="card-head">
            <h3>Recent activity</h3>
            <a className="link-button" href="#/activity">See all <Icon name="arrow" size={14} /></a>
          </div>
          {audit.length === 0 ? (
            <p className="muted">Nothing recorded yet. Run the crew to get started.</p>
          ) : (
            <ul className="timeline">
              {audit.slice(0, 5).map((entry) => (
                <li key={entry.id}>
                  <strong>{entry.action.replaceAll('_', ' ').toLowerCase()}</strong>
                  <span className="muted small">{entry.actor} · {entry.reference} · {niceDate(entry.at_date)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}
