import { useCallback, useEffect, useState } from 'react'
import { api, remember } from './api.js'
import { useSettings } from './settings.js'
import { Avatar, Icon, niceDate } from './ui.jsx'
import Activity from './pages/Activity.jsx'
import Agents from './pages/Agents.jsx'
import Factory from './pages/Factory.jsx'
import Home from './pages/Home.jsx'
import Notifications from './pages/Notifications.jsx'
import Reports from './pages/Reports.jsx'
import Operations from './pages/Operations.jsx'
import Settings from './pages/Settings.jsx'
import SignIn from './pages/SignIn.jsx'

const PAGES = [
  { id: 'home', label: 'Home', icon: 'home', title: 'Home' },
  { id: 'agents', label: 'Agents', icon: 'chat', title: 'Talk to your crew' },
  { id: 'operations', label: 'Operations', icon: 'play', title: 'Operations' },
  { id: 'notifications', label: 'Notifications', icon: 'bell', title: 'Notifications' },
  { id: 'reports', label: 'Reports', icon: 'report', title: "Manager's reports" },
  { id: 'factory', label: 'Factory', icon: 'factory', title: 'Factory records' },
  { id: 'activity', label: 'Activity', icon: 'list', title: 'Activity log' },
  { id: 'settings', label: 'Settings', icon: 'settings', title: 'Settings' },
]
const POLL_MS = 1500

function pageFromHash() {
  const id = window.location.hash.replace('#/', '').split('?')[0]
  return PAGES.some((page) => page.id === id) ? id : 'home'
}

export default function App() {
  const [me, setMe] = useState(null)
  const [settings, updateSettings] = useSettings()

  const checkMe = useCallback(() => {
    api.me().then(setMe).catch(() => setMe({ sign_in_required: false, name: null }))
  }, [])

  useEffect(() => {
    checkMe()
    window.addEventListener('signed-out', checkMe)
    return () => window.removeEventListener('signed-out', checkMe)
  }, [checkMe])

  return (
    <>
      <div className="backdrop" aria-hidden="true" />
      {!me ? (
        <p className="loading">Loading…</p>
      ) : me.sign_in_required && !me.name ? (
        <SignIn onSignedIn={checkMe} />
      ) : (
        <Shell
          me={me}
          settings={settings}
          updateSettings={updateSettings}
          onSignOut={async () => {
            await api.logout()
            checkMe()
          }}
        />
      )}
    </>
  )
}

function Shell({ me, settings, updateSettings, onSignOut }) {
  const [page, setPage] = useState(pageFromHash)
  const [overview, setOverview] = useState(null)
  const [audit, setAudit] = useState([])
  const [runId, setRunId] = useState(() => remember.get('controlRoom.runId'))
  const [run, setRun] = useState(null)
  const [chats, setChats] = useState({})
  const [unread, setUnread] = useState(0)

  const checkUnread = useCallback(() => {
    api.unread().then((body) => setUnread(body.unread)).catch(() => {})
  }, [])

  // The bell's count: checked when the app opens, every 30 seconds, and after crew runs.
  useEffect(() => {
    api.notifications().then((body) => setUnread(body.unread)).catch(() => {})
    const timer = setInterval(checkUnread, 30000)
    return () => clearInterval(timer)
  }, [checkUnread])
  const [error, setError] = useState('')

  useEffect(() => {
    const onHash = () => {
      setPage(pageFromHash())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const go = (id) => {
    window.location.hash = `#/${id}`
  }

  const refresh = useCallback(async () => {
    try {
      const [facts, log] = await Promise.all([api.overview(), api.audit()])
      setOverview(facts)
      setAudit(log)
      setError('')
    } catch (problem) {
      setError(`Can't reach the server. ${problem.message}`)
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
        checkUnread()
        if (latest.working) timer = setTimeout(check, POLL_MS)
        else refresh()
      } catch {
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
  }, [runId, refresh, checkUnread])

  const crew = {
    run,
    async start(focus) {
      const started = await api.startRun(settings.mode, focus)
      setRun(null)
      setRunId(started.run_id)
      remember.set('controlRoom.runId', started.run_id)
    },
    async reload() {
      if (runId) setRun(await api.run(runId))
      await refresh()
    },
    clear() {
      setRun(null)
      setRunId(null)
      remember.set('controlRoom.runId', null)
    },
  }

  const current = PAGES.find((item) => item.id === page)
  const shared = { me, settings, updateSettings, overview, audit, refresh, crew, go, setUnread }

  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="#/home">
          <span className="logo" aria-hidden="true">◆</span>
          <span>
            <strong>Agentic Supply</strong>
            <small>Chain Crew</small>
          </span>
        </a>
        <nav aria-label="Pages">
          {PAGES.map((item) => (
            <a
              key={item.id}
              href={`#/${item.id}`}
              className={page === item.id ? 'nav-item on' : 'nav-item'}
              aria-current={page === item.id ? 'page' : undefined}
            >
              <Icon name={item.icon} />
              <span>{item.label}</span>
              {item.id === 'operations' && run?.approval && (
                <span className="dot" title="Waiting for your decision" />
              )}
              {item.id === 'notifications' && unread > 0 && (
                <span className="nav-count">{unread > 99 ? '99+' : unread}</span>
              )}
            </a>
          ))}
        </nav>
        <div className="me">
          <Avatar text={me.name || 'Guest'} />
          <span className="me-text">
            <strong>{me.name || 'Guest'}</strong>
            <small>{me.email || 'Local mode'}</small>
          </span>
          {me.name && (
            <button className="icon-button" onClick={onSignOut} title="Sign out" aria-label="Sign out">
              <Icon name="logout" />
            </button>
          )}
        </div>
      </aside>

      <main className="content">
        <header className="topbar">
          <h1>{current.title}</h1>
          <div className="topbar-right">
            <button className="bell" onClick={() => go('notifications')}
              aria-label={`Notifications, ${unread} unread`} title="Notifications">
              <Icon name="bell" />
              {unread > 0 && <span className="bell-count">{unread > 99 ? '99+' : unread}</span>}
            </button>
            <span className="chip" title="All factory data is made up, and its date is simulated">
              Sample factory · {niceDate(overview?.today)}
            </span>
            <button className={`chip mode ${settings.mode}`} onClick={() => go('settings')}
              title="Change in Settings">
              {settings.mode === 'live' ? 'Live AI' : 'Practice mode'}
            </button>
          </div>
        </header>
        {error && <p className="alert" role="alert">{error}</p>}
        <div className="page">
          {page === 'home' && <Home {...shared} />}
          {page === 'agents' && <Agents {...shared} chats={chats} setChats={setChats} />}
          {page === 'operations' && <Operations {...shared} />}
          {page === 'notifications' && <Notifications {...shared} />}
          {page === 'reports' && <Reports {...shared} />}
          {page === 'factory' && <Factory {...shared} />}
          {page === 'activity' && <Activity {...shared} />}
          {page === 'settings' && <Settings {...shared} />}
        </div>
      </main>
    </div>
  )
}
