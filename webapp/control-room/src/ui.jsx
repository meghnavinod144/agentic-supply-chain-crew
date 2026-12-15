// Small building blocks shared by every page: icons, badges, text formatting.

const PATHS = {
  home: 'M3 11.5 12 4l9 7.5M5.5 9.8V20h5v-5.5h3V20h5V9.8',
  chat: 'M4 5h16v11H9l-5 4z',
  play: 'M7 4.5v15l12-7.5z',
  factory: 'M3 20V10l5 3V10l5 3V6h3v14zM16 20V4h5v16',
  list: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01',
  settings: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.4 13.5l1.6 1.2-2 3.4-1.9-.7a7 7 0 0 1-2 1.2L14.8 21h-4l-.3-2.1a7 7 0 0 1-2-1.2l-1.9.7-2-3.4 1.6-1.2a7 7 0 0 1 0-2.4L4.6 9.3l2-3.4 1.9.7a7 7 0 0 1 2-1.2L10.8 3h4l.3 2.1a7 7 0 0 1 2 1.2l1.9-.7 2 3.4-1.6 1.2a7 7 0 0 1 0 2.4z',
  mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3',
  clip: 'M20 12.5 12.5 20a5 5 0 0 1-7-7L13 5.5a3.3 3.3 0 0 1 4.7 4.7l-7.4 7.4a1.7 1.7 0 0 1-2.4-2.4L15 8.4',
  send: 'M4 12 20 4l-6 16-3-7z',
  logout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11',
  alert: 'M12 4 2.5 20h19zM12 10v4M12 17h.01',
  check: 'M5 12.5 10 17 19 7',
  close: 'M6 6l12 12M18 6 6 18',
  arrow: 'M5 12h14M13 6l6 6-6 6',
  refresh: 'M20 12a8 8 0 1 1-2.4-5.7M20 4v5h-5',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0',
  report: 'M7 3h7l4 4v14H7zM14 3v4h4M10 12h6M10 16h6M10 8h2',
  print: 'M7 9V4h10v5M7 17H5v-6h14v6h-2M8 14h8v6H8z',
}

export function Icon({ name, size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

export function Badge({ tone = 'info', children }) {
  return <span className={`badge ${tone}`}>{children}</span>
}

export function Avatar({ text, tone = 'blue', size = 'md' }) {
  const initials = text.split(' ').map((part) => part[0]).join('').slice(0, 2).toUpperCase()
  return <span className={`avatar ${tone} ${size}`} aria-hidden="true">{initials}</span>
}

// Shows **bold**, _italic_ and "- " list lines, without ever treating text as HTML.
export function RichText({ text }) {
  const blocks = []
  let list = []
  const flush = () => {
    if (list.length) blocks.push(<ul key={`l${blocks.length}`}>{list}</ul>)
    list = []
  }
  text.split('\n').forEach((line, index) => {
    if (/^\s*[-*] /.test(line)) {
      list.push(<li key={index}><Inline text={line.replace(/^\s*[-*] /, '')} /></li>)
    } else {
      flush()
      if (line.trim()) blocks.push(<p key={index}><Inline text={line} /></p>)
    }
  })
  flush()
  return <div className="rich">{blocks}</div>
}

function Inline({ text }) {
  return text.split(/(\*\*[^*]+\*\*|_[^_]+_)/g).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={index}>{part.slice(2, -2)}</strong>
    if (part.startsWith('_') && part.endsWith('_') && part.length > 2) return <em key={index}>{part.slice(1, -1)}</em>
    return <span key={index}>{part}</span>
  })
}

export function rupees(value) {
  return `₹${Math.round(value).toLocaleString('en-IN')}`
}

export function niceDate(iso) {
  if (!iso) return '—'
  const date = new Date(`${iso}T00:00:00`)
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

export function percent(value) {
  return `${Math.round(value * 100)}%`
}

// One open problem, described the same way on every page.
export function ProblemSummary({ problem }) {
  if (problem.kind === 'MACHINE_DOWN') {
    return (
      <>
        <p className="big"><strong>{problem.machine_name}</strong> is down, so order{' '}
          {problem.production_order_id} is blocked.</p>
        <div className="facts">
          <span><strong>{problem.qty_remaining}</strong><small>units still to make</small></span>
          <span><strong>{problem.product_id}</strong><small>product</small></span>
          <span><strong>{niceDate(problem.need_by)}</strong><small>due</small></span>
          <span><strong>{problem.customers_at_risk.join(', ') || '—'}</strong><small>customer orders at risk</small></span>
        </div>
      </>
    )
  }
  return (
    <>
      <p className="big"><strong>{problem.supplier_name}</strong> order {problem.reference} is{' '}
        {problem.days_late} days late.</p>
      <div className="facts">
        <span><strong>{problem.shortage_qty}</strong><small>units short</small></span>
        <span><strong>{problem.material_id}</strong><small>material</small></span>
        <span><strong>{niceDate(problem.need_by)}</strong><small>needed by</small></span>
        <span><strong>{problem.customers_at_risk.join(', ') || '—'}</strong><small>customer orders at risk</small></span>
      </div>
    </>
  )
}

export const KIND_LABEL = { SUPPLIER_DELAY: 'Late supplier', MACHINE_DOWN: 'Machine down' }

export function EmptyState({ title, text, action }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      <p className="muted">{text}</p>
      {action}
    </div>
  )
}
