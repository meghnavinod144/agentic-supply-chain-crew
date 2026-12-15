import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { Badge, niceDate, percent, rupees } from '../ui.jsx'

const TABS = [
  ['stock', 'Stock'],
  ['suppliers', 'Suppliers'],
  ['purchase_orders', 'Purchase orders'],
  ['production', 'Production'],
  ['sales_orders', 'Customer orders'],
  ['shipments', 'Shipments'],
  ['quality', 'Quality'],
]

const TONES = {
  OPEN: 'info', RECEIVED: 'good', DELIVERED: 'good', SHIPPED: 'info', PLANNED: 'info',
  RUNNING: 'good', DONE: 'good', BLOCKED: 'bad', DOWN: 'bad', IDLE: 'info', DELAYED: 'warn',
  IN_TRANSIT: 'info', CANCELLED: 'bad', RETURNED: 'warn',
}

function Status({ value }) {
  return <Badge tone={TONES[value] ?? 'info'}>{value.replaceAll('_', ' ').toLowerCase()}</Badge>
}

export default function Factory() {
  const [data, setData] = useState(null)
  const [tab, setTab] = useState('stock')
  const [error, setError] = useState('')

  useEffect(() => {
    api.factory().then(setData).catch((problem) => setError(problem.message))
  }, [])

  if (error) return <p className="alert">{error}</p>
  if (!data) return <p className="muted">Loading the factory records…</p>

  return (
    <div className="stack">
      <section className="card">
        <div className="tabs-row" role="tablist" aria-label="Factory records">
          {TABS.map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id}
              className={tab === id ? 'tab on' : 'tab'} onClick={() => setTab(id)}>
              {label}
            </button>
          ))}
        </div>
        <div className="table-wrap">{TABLES[tab](data)}</div>
      </section>
      {tab === 'stock' && (
        <section className="card">
          <h3>Warehouse space</h3>
          {data.warehouses.map((w) => (
            <div className="bar-row" key={w.warehouse_id}>
              <span>{w.name}</span>
              <div className="bar"><div style={{ width: `${(w.units_stored / w.capacity_units) * 100}%` }} /></div>
              <span className="muted small">{w.units_stored} / {w.capacity_units}</span>
            </div>
          ))}
        </section>
      )}
    </div>
  )
}

const TABLES = {
  stock: (data) => (
    <table>
      <thead><tr><th>Material</th><th>Type</th><th>Warehouse</th><th className="num">Quantity</th><th>Next expiry</th></tr></thead>
      <tbody>
        {data.stock.map((row) => (
          <tr key={`${row.material_id}-${row.warehouse_id}`}>
            <td><strong>{row.name}</strong><small className="muted block">{row.material_id}</small></td>
            <td>{row.kind.toLowerCase()}</td>
            <td>{row.warehouse_id}</td>
            <td className="num">{row.qty} {row.unit}</td>
            <td>{row.next_expiry ? niceDate(row.next_expiry) : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
  suppliers: (data) => (
    <table>
      <thead><tr><th>Supplier</th><th>City</th><th className="num">On time</th><th className="num">Quality</th><th className="num">Materials</th><th>Status</th></tr></thead>
      <tbody>
        {data.suppliers.map((s) => (
          <tr key={s.id}>
            <td><strong>{s.name}</strong></td>
            <td>{s.city}</td>
            <td className="num">{percent(s.on_time_rate)}</td>
            <td className="num">{percent(s.quality_score)}</td>
            <td className="num">{s.materials}</td>
            <td>{s.active ? <Badge tone="good">active</Badge> : <Badge tone="bad">inactive</Badge>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
  purchase_orders: (data) => (
    <table>
      <thead><tr><th>Order</th><th>Supplier</th><th>Material</th><th className="num">Qty</th><th className="num">Value</th><th>Promised</th><th>Expected</th><th>Status</th></tr></thead>
      <tbody>
        {data.purchase_orders.map((po) => (
          <tr key={po.id}>
            <td><strong>{po.id}</strong></td>
            <td>{po.supplier_name}</td>
            <td>{po.material_id}</td>
            <td className="num">{po.qty}</td>
            <td className="num">{rupees(po.qty * po.unit_price_inr)}</td>
            <td>{niceDate(po.promised_date)}</td>
            <td className={po.expected_date > po.promised_date ? 'late' : ''}>{niceDate(po.expected_date)}</td>
            <td><Status value={po.status} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
  production: (data) => (
    <table>
      <thead><tr><th>Order</th><th>Product</th><th>Machine</th><th className="num">Done</th><th>Start</th><th>Due</th><th>Status</th></tr></thead>
      <tbody>
        {data.production.map((o) => (
          <tr key={o.id}>
            <td><strong>{o.id}</strong></td>
            <td>{o.product_id}</td>
            <td>{o.machine_name} <Status value={o.machine_status} /></td>
            <td className="num">{o.qty_done} / {o.qty}</td>
            <td>{niceDate(o.start_date)}</td>
            <td>{niceDate(o.due_date)}</td>
            <td><Status value={o.status} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
  sales_orders: (data) => (
    <table>
      <thead><tr><th>Order</th><th>Customer</th><th>Product</th><th className="num">Qty</th><th>Promised</th><th>Status</th></tr></thead>
      <tbody>
        {data.sales_orders.map((o) => (
          <tr key={o.id}>
            <td><strong>{o.id}</strong></td>
            <td>{o.customer_name}</td>
            <td>{o.product_id}</td>
            <td className="num">{o.qty}</td>
            <td>{niceDate(o.promised_date)}</td>
            <td><Status value={o.status} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
  shipments: (data) => (
    <table>
      <thead><tr><th>Shipment</th><th>Customer</th><th>Carrier</th><th>Arrives</th><th className="num">Days late</th><th className="num">Damaged</th><th>Status</th></tr></thead>
      <tbody>
        {data.shipments.map((s) => (
          <tr key={s.id}>
            <td><strong>{s.id}</strong><small className="muted block">{s.sales_order_id}</small></td>
            <td>{s.customer_name}</td>
            <td>{s.carrier}</td>
            <td>{niceDate(s.eta)}</td>
            <td className={`num ${s.days_after_promise ? 'late' : ''}`}>{s.days_after_promise}</td>
            <td className={`num ${s.damaged_qty ? 'late' : ''}`}>{s.damaged_qty}</td>
            <td><Status value={s.status} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
  quality: (data) => (
    <table>
      <thead><tr><th>Production order</th><th>Product</th><th>Machine</th><th className="num">Checked</th><th className="num">Passed</th><th className="num">Rejected</th><th className="num">Reject rate</th></tr></thead>
      <tbody>
        {data.quality.map((q) => (
          <tr key={q.production_order_id}>
            <td><strong>{q.production_order_id}</strong></td>
            <td>{q.product_id}</td>
            <td>{q.machine_id}</td>
            <td className="num">{q.checked}</td>
            <td className="num">{q.checked - q.rejected}</td>
            <td className="num">{q.rejected}</td>
            <td className={`num ${q.above_limit ? 'late' : ''}`}>{percent(q.reject_rate)}{q.above_limit ? ' ⚠' : ''}</td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
}
