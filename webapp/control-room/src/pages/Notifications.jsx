import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { Avatar, Badge, EmptyState, Icon, RichText, niceDate } from '../ui.jsx'

const AGENTS = ['manager', 'supplier', 'inventory', 'production', 'logistics', 'quality', 'risk']
const NAME = (id) => id.charAt(0).toUpperCase() + id.slice(1)
const TONE = { critical: 'bad', warning: 'warn', success: 'good', info: 'info' }
const LABEL = { critical: 'Urgent', warning: 'Attention', success: 'Done', info: 'Update' }
const PAGES = { operations: 'Operations', factory: 'Factory records' }

function timeOf(stamp) {
  return new Date(stamp).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export default function Notifications({ go, setUnread }) {
  const [items, setItems] = useState([])
  const [loaded, setLoaded] = useState(false)
  const [show, setShow] = useState('all')
  const [agent, setAgent] = useState('all')
  const [openId, setOpenId] = useState(null)
  const [error, setError] = useState('')

  async function load() {
    try {
      const body = await api.notifications()
      setItems(body.items)
      setUnread(body.unread)
      setLoaded(true)
    } catch (problem) {
      setError(problem.message)
    }
  }

  useEffect(() => {
    load()
  }, [])

  async function open(item) {
    setOpenId(item.id)
    if (!item.is_read) {
      const body = await api.markRead(item.id)
      setUnread(body.unread)
      setItems((all) => all.map((n) => (n.id === item.id ? { ...n, is_read: true } : n)))
    }
  }

  async function readAll() {
    await api.markAllRead()
    setUnread(0)
    setItems((all) => all.map((n) => ({ ...n, is_read: true })))
  }

  const shown = items.filter((n) => (show === 'all' || !n.is_read) && (agent === 'all' || n.agent === agent))
  const opened = items.find((n) => n.id === openId) || null
  const unreadCount = items.filter((n) => !n.is_read).length

  if (error) return <p className="alert">{error}</p>
  if (!loaded) return <p className="muted">Loading notifications…</p>

  return (
    <div className="inbox">
      <section className="card inbox-list" aria-label="Notifications">
        <div className="inbox-tools">
          <div className="segmented small-seg" role="radiogroup" aria-label="Show">
            <button role="radio" aria-checked={show === 'all'} className={show === 'all' ? 'on' : ''} onClick={() => setShow('all')}>All</button>
            <button role="radio" aria-checked={show === 'unread'} className={show === 'unread' ? 'on' : ''} onClick={() => setShow('unread')}>
              Unread {unreadCount > 0 && `(${unreadCount})`}
            </button>
          </div>
          <select value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="From agent">
            <option value="all">All agents</option>
            {AGENTS.map((id) => <option key={id} value={id}>{NAME(id)}</option>)}
          </select>
          <button className="link-button" onClick={readAll} disabled={!unreadCount}>Mark all read</button>
        </div>
        {shown.length === 0 ? (
          <EmptyState title="You're all caught up" text="New updates from the crew will appear here." />
        ) : (
          <ul className="inbox-items">
            {shown.map((item) => (
              <li key={item.id}>
                <button className={`inbox-item ${item.is_read ? '' : 'unread'} ${item.id === openId ? 'open' : ''}`}
                  onClick={() => open(item)}>
                  <Avatar text={NAME(item.agent)} tone={item.agent === 'manager' ? 'navy' : 'blue'} size="sm" />
                  <span className="inbox-text">
                    <span className="inbox-top">
                      <strong>{item.title}</strong>
                    </span>
                    <small className="muted">{NAME(item.agent)} · {timeOf(item.created_at)}</small>
                  </span>
                  <Badge tone={TONE[item.severity]}>{LABEL[item.severity]}</Badge>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card inbox-detail" aria-live="polite">
        {opened ? (
          <>
            <div className="detail-head">
              <Avatar text={NAME(opened.agent)} tone={opened.agent === 'manager' ? 'navy' : 'blue'} />
              <div>
                <strong>{NAME(opened.agent)} agent</strong>
                <small className="muted block">
                  {timeOf(opened.created_at)} · factory date {niceDate(opened.factory_day)}
                  {opened.reference ? ` · ${opened.reference}` : ''}
                </small>
              </div>
              <Badge tone={TONE[opened.severity]}>{LABEL[opened.severity]}</Badge>
            </div>
            <h2>{opened.title}</h2>
            <RichText text={opened.body} />
            {opened.link_page && (
              <button className="primary" onClick={() => go(opened.link_page)}>
                Open {PAGES[opened.link_page] ?? opened.link_page} <Icon name="arrow" />
              </button>
            )}
          </>
        ) : (
          <EmptyState title="Select a notification" text="Its full details will show here." />
        )}
      </section>
    </div>
  )
}
