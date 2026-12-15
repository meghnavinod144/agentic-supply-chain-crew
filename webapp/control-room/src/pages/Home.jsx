import { CREW, STATUS_TEXT } from '../crew.js'
import { Avatar, Badge, Icon, niceDate } from '../ui.jsx'

function greeting() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export default function Home({ me, overview, audit, crew, go }) {
  if (!overview) return <p className="muted">Loading the factory…</p>
  const firstName = (me.name || '').split(' ')[0]
  const open = overview.disruptions.filter((d) => d.status !== 'RESOLVED')
  const late = overview.late_orders[0]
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
            <h3>Supply problem</h3>
            {run && <Badge tone={run.approval ? 'warn' : 'info'}>{STATUS_TEXT[run.status] ?? run.status}</Badge>}
          </div>
          {late ? (
            <>
              <p className="big">
                <strong>{late.supplier_name}</strong> order {late.id} is{' '}
                <strong>{Math.round(late.days_late)} days late</strong>.
              </p>
              <p className="muted">
                {late.qty} units of {late.material_id} for {late.warehouse_id}. The crew can work out
                what this affects and how to fix it.
              </p>
              <button className="primary" onClick={() => go('operations')}>
                {run?.approval ? 'Review the decision' : 'Open Operations'} <Icon name="arrow" />
              </button>
            </>
          ) : (
            <p className="muted">No supplier orders are late. Nothing needs the crew right now.</p>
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

      <div className="grid-2">
        <section className="card">
          <div className="card-head">
            <h3>Your crew</h3>
            <a className="link-button" href="#/agents">Chat <Icon name="arrow" size={14} /></a>
          </div>
          <div className="crew-mini">
            {[{ id: 'manager', name: 'Manager', job: 'Coordinates the crew' }, ...CREW].map((member) => (
              <a key={member.id} className="crew-chip" href={`#/agents?${member.id}`}>
                <Avatar text={member.name} tone={member.id === 'manager' ? 'navy' : 'blue'} size="sm" />
                <span>
                  <strong>{member.name}</strong>
                  <small className="muted">{member.job}</small>
                </span>
              </a>
            ))}
          </div>
        </section>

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
