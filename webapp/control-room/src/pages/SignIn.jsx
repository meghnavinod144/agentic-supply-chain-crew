import { useState } from 'react'
import { api } from '../api.js'

const HIGHLIGHTS = [
  ['Six AI agents', 'Supplier, inventory, production, logistics, quality and risk work as one crew.'],
  ['You stay in control', 'Nothing changes in the factory until you approve it.'],
  ['Every step recorded', 'Each decision is checked in the database and kept in an audit log.'],
]

export default function SignIn({ onSignedIn }) {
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
