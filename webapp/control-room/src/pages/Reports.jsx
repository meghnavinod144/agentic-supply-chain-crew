import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import { Badge, EmptyState, Icon, niceDate, percent, rupees } from '../ui.jsx'

const PERIOD_LABEL = { weekly: 'Weekly', monthly: 'Monthly', yearly: 'Yearly' }

export default function Reports({ settings }) {
  const [list, setList] = useState(null)
  const [filters, setFilters] = useState({ period: '', year: '', covering: '' })
  const [openId, setOpenId] = useState(null)
  const [report, setReport] = useState(null)
  const [making, setMaking] = useState({ period: 'weekly', date: '' })
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  const load = useCallback(async () => {
    const query = Object.fromEntries(Object.entries(filters).filter(([, value]) => value))
    try {
      const body = await api.reports(query)
      setList(body)
      setMaking((current) => ({ ...current, date: current.date || body.today }))
      if (!openId && body.items[0]) setOpenId(body.items[0].id)
    } catch (problem) {
      setMessage(problem.message)
    }
  }, [filters, openId])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (openId) api.report(openId).then(setReport).catch((problem) => setMessage(problem.message))
  }, [openId])

  async function create() {
    setBusy(true)
    setMessage('')
    try {
      const made = await api.createReport({ ...making, mode: settings.mode })
      setOpenId(made.id)
      setReport(made)
      await load()
    } catch (problem) {
      setMessage(problem.message)
    } finally {
      setBusy(false)
    }
  }

  if (!list) return <p className="muted">Loading reports…</p>
  const years = [2026, 2025, 2027]

  return (
    <div className="stack">
      <section className="card report-tools">
        <div className="tool-group">
          <span className="eyebrow">Find reports</span>
          <div className="actions">
            <select value={filters.period} onChange={(e) => setFilters({ ...filters, period: e.target.value })} aria-label="Report type">
              <option value="">All types</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
              <option value="yearly">Yearly</option>
            </select>
            <select value={filters.year} onChange={(e) => setFilters({ ...filters, year: e.target.value })} aria-label="Year">
              <option value="">Any year</option>
              {years.map((year) => <option key={year} value={year}>{year}</option>)}
            </select>
            <input type="date" value={filters.covering} aria-label="Reports covering this date"
              onChange={(e) => setFilters({ ...filters, covering: e.target.value })} />
            {(filters.period || filters.year || filters.covering) && (
              <button className="link-button" onClick={() => setFilters({ period: '', year: '', covering: '' })}>Clear</button>
            )}
          </div>
        </div>
        <div className="tool-group">
          <span className="eyebrow">Ask the Manager for a report</span>
          <div className="actions">
            <select value={making.period} onChange={(e) => setMaking({ ...making, period: e.target.value })} aria-label="New report type">
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
              <option value="yearly">Yearly</option>
            </select>
            <input type="date" value={making.date} aria-label="Date the report should cover"
              onChange={(e) => setMaking({ ...making, date: e.target.value })} />
            <button className="primary" onClick={create} disabled={busy}>
              <Icon name="report" /> {busy ? 'Writing…' : 'Create report'}
            </button>
          </div>
        </div>
      </section>
      <p className="muted small">
        The Manager writes a <strong>{list.schedule}</strong> report automatically. Change this in Settings.
        {settings.mode === 'live' ? ' In Live AI mode, the Manager’s AI writes the summary.' : ''}
      </p>
      {message && <p className="alert" role="alert">{message}</p>}

      <div className="reports-grid">
        <section className="card report-list" aria-label="Reports">
          {list.items.length === 0 ? (
            <EmptyState title="No reports match" text="Try other filters, or create one." />
          ) : (
            <ul>
              {list.items.map((item) => (
                <li key={item.id}>
                  <button className={item.id === openId ? 'report-item open' : 'report-item'} onClick={() => setOpenId(item.id)}>
                    <span>
                      <strong>{PERIOD_LABEL[item.period]} report</strong>
                      <small className="muted block">{niceDate(item.start_date)} – {niceDate(item.end_date)}</small>
                    </span>
                    <Badge tone="info">{item.period}</Badge>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card report-view">
          {report ? <ReportView report={report} /> : <EmptyState title="Select a report" text="It will open here." />}
        </section>
      </div>
    </div>
  )
}

function ReportView({ report }) {
  const { manager, supplier, inventory, production, logistics, quality } = report.data
  return (
    <article className="report-doc">
      <header className="report-head">
        <div>
          <span className="eyebrow">{PERIOD_LABEL[report.period]} report · prepared by the Manager</span>
          <h2>{niceDate(report.start_date)} – {niceDate(report.end_date)}</h2>
          <small className="muted">Created {new Date(report.created_at).toLocaleString('en-IN')}</small>
        </div>
        <button onClick={() => window.print()}><Icon name="print" /> Print or save as PDF</button>
      </header>

      <section>
        <h3>Summary</h3>
        <p>{report.summary}</p>
        <small className="muted">Summary {report.summary_source}. All numbers come from the factory's records.</small>
      </section>

      <div className="kpis">
        <span><strong>{rupees(manager.total_saving_inr)}</strong><small>saved vs the cheapest on-time purchase</small></span>
        <span><strong>{manager.customer_days_late_avoided}</strong><small>customer days of delay avoided</small></span>
        <span><strong>{manager.problems_found}</strong><small>supply problems found</small></span>
        <span><strong>{manager.decisions_carried_out}</strong><small>approved decisions carried out</small></span>
        <span><strong>{quality.pass_rate == null ? '—' : percent(quality.pass_rate)}</strong><small>quality pass rate</small></span>
      </div>

      <section>
        <h3>Manager: decisions</h3>
        {manager.decisions.length === 0 ? (
          <p className="muted">No decisions were carried out in this period.</p>
        ) : (
          <table>
            <thead><tr><th>Date</th><th>Problem</th><th>Action</th><th className="num">Cost</th><th className="num">Saving</th><th className="num">Delay avoided</th></tr></thead>
            <tbody>
              {manager.decisions.map((d) => (
                <tr key={`${d.reference}-${d.action_ref}`}>
                  <td className="nowrap">{niceDate(d.date)}</td><td>{d.reference}</td><td>{d.option_id} ({d.action_ref})</td>
                  <td className="num">{rupees(d.cost_inr)}</td><td className="num">{rupees(d.saving_inr)}</td><td className="num">{d.days_avoided} day(s)</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted small">
          {manager.rejected} rejected · {manager.handed_to_a_person} handed to a person · {manager.problems_resolved} of {manager.problems_found} problems resolved
        </p>
      </section>

      <div className="report-sections">
        <ReportSection title="Supplier" items={[
          ...supplier.late_orders.map((o) => `${o.supplier} order ${o.id} is ${o.days_late} days late`),
          ...supplier.suppliers_with_warnings.map((s) => `${s.name}: ${s.warnings.join('; ')}`),
        ]} />
        <ReportSection title="Inventory" items={[
          ...inventory.low_stock.map((m) => `${m.name} is low: ${m.stock} of ${m.reorder_point}`),
          ...inventory.expiring_within_30_days.map((l) => `${l.material} lot ${l.lot} (${l.qty}) expires ${niceDate(l.expires)}`),
          ...inventory.waste.map((w) => `Waste: ${w.qty} ${w.material} (${w.reason})`),
        ]} />
        <ReportSection title="Production" items={[
          `${production.open_orders} open production order(s)`,
          ...production.machines_down.map((m) => `${m} is down`),
          ...production.blocked_orders.map((o) => `${o} is blocked`),
        ]} />
        <ReportSection title="Logistics" items={[
          `${logistics.active_shipments} active shipment(s)`,
          ...logistics.delayed.map((s) => `${s} is delayed`),
          ...(logistics.damaged_units ? [`${logistics.damaged_units} damaged unit(s) in transit`] : []),
        ]} />
        <ReportSection title="Quality" items={[
          `${quality.passed} of ${quality.checked} inspected units passed`,
          ...quality.orders_above_limit.map((o) => `${o} is above the reject limit`),
          ...quality.repeated_defects.map((d) => `Repeated defect: ${d}`),
        ]} />
      </div>
      <p className="muted small">Stock, machine, shipment and quality figures show the factory when the report was created.</p>
    </article>
  )
}

function ReportSection({ title, items }) {
  return (
    <section className="report-section">
      <h3>{title}</h3>
      {items.length === 0 ? <p className="muted small">Nothing to report.</p> : (
        <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
      )}
    </section>
  )
}
