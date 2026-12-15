import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { Avatar, Icon, RichText } from '../ui.jsx'

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
const FILE_TYPES = '.csv,.tsv,.txt,.json,.md'
const MAX_FILE_BYTES = 200 * 1024

function chosenFromHash() {
  return window.location.hash.split('?')[1] || 'manager'
}

export default function Agents({ settings, chats, setChats, go }) {
  const [cards, setCards] = useState([])
  const [active, setActive] = useState(chosenFromHash)
  const [message, setMessage] = useState('')
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [listening, setListening] = useState(false)
  const recognition = useRef(null)
  const fileInput = useRef(null)
  const bottom = useRef(null)

  useEffect(() => {
    api.agents().then(setCards).catch((problem) => setNotice(problem.message))
  }, [])

  const history = chats[active] || []
  const card = cards.find((item) => item.id === active)

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [history.length, busy])

  function choose(id) {
    setActive(id)
    setNotice('')
    window.history.replaceState(null, '', `#/agents?${id}`)
  }

  function addTurn(member, turn) {
    setChats((all) => ({ ...all, [member]: [...(all[member] || []), turn] }))
  }

  async function send(text = message) {
    const question = text.trim()
    if (!question && !file) {
      setNotice('Type a question first.')
      return
    }
    const member = active
    const earlier = (chats[member] || []).map(({ role, text: said }) => ({ role, text: said }))
    addTurn(member, { role: 'user', text: question || `Attached ${file.name}`, file: file?.name })
    setMessage('')
    setNotice('')
    setBusy(true)
    const attachment = file
    setFile(null)
    try {
      const answer = await api.chat(member, {
        message: question, mode: settings.mode, history: earlier,
        attachment: attachment ? { name: attachment.name, text: attachment.text } : null,
      })
      addTurn(member, { role: 'assistant', text: answer.reply, mode: answer.mode,
        tools: answer.tool_calls.map((call) => call.tool) })
    } catch (problem) {
      addTurn(member, { role: 'assistant', text: problem.message, failed: true })
    } finally {
      setBusy(false)
    }
  }

  async function pickFile(event) {
    const picked = event.target.files[0]
    event.target.value = ''
    if (!picked) return
    if (picked.size > MAX_FILE_BYTES) {
      setNotice('That file is too large. Keep it under 200 KB.')
      return
    }
    setFile({ name: picked.name, text: await picked.text() })
    setNotice('')
  }

  function toggleVoice() {
    if (!SpeechRecognition) {
      setNotice("Voice input isn't available in this browser. Try Google Chrome.")
      return
    }
    if (listening) {
      recognition.current?.stop()
      return
    }
    const listener = new SpeechRecognition()
    listener.lang = 'en-IN'
    listener.interimResults = true
    listener.onresult = (event) => {
      const said = Array.from(event.results).map((result) => result[0].transcript).join('')
      setMessage(said)
    }
    listener.onerror = (event) => {
      setNotice(event.error === 'not-allowed'
        ? 'Allow microphone access in your browser to use voice.'
        : "Didn't catch that. Try again.")
    }
    listener.onend = () => setListening(false)
    recognition.current = listener
    setListening(true)
    setNotice('')
    listener.start()
  }

  return (
    <div className="agents-page">
      <aside className="agent-list card" aria-label="Crew members">
        <h3>Crew members</h3>
        {cards.map((item) => (
          <button key={item.id} className={item.id === active ? 'agent-item on' : 'agent-item'}
            onClick={() => choose(item.id)} aria-pressed={item.id === active}>
            <Avatar text={item.name} tone={item.id === 'manager' ? 'navy' : 'blue'} />
            <span>
              <strong>{item.name}</strong>
              <small className="muted">{item.job}</small>
            </span>
            {(chats[item.id] || []).length > 0 && <span className="count-pill">{(chats[item.id] || []).length}</span>}
          </button>
        ))}
      </aside>

      <section className="chat card" aria-label={`Chat with ${card?.name ?? 'agent'}`}>
        <header className="chat-head">
          {card && <Avatar text={card.name} tone={active === 'manager' ? 'navy' : 'blue'} />}
          <div>
            <strong>{card?.name ?? '…'}</strong>
            <small className="muted">{card?.job}</small>
          </div>
          <button className={`chip mode ${settings.mode}`} onClick={() => go('settings')}>
            {settings.mode === 'live' ? 'Live AI' : 'Practice mode'}
          </button>
        </header>

        <div className="messages" aria-live="polite">
          {history.length === 0 && card && (
            <div className="welcome">
              <Avatar text={card.name} tone={active === 'manager' ? 'navy' : 'blue'} size="lg" />
              <h3>Ask {card.name} anything</h3>
              <p className="muted">
                {card.name} reads the factory's records to answer. It can't change anything:
                changes go through the crew on the Operations page.
              </p>
              <div className="suggestions">
                {card.examples.map((example) => (
                  <button key={example} onClick={() => send(example)}>{example}</button>
                ))}
              </div>
            </div>
          )}
          {history.map((turn, index) => (
            <div key={index} className={`bubble ${turn.role} ${turn.failed ? 'failed' : ''}`}>
              {turn.role === 'assistant' ? <RichText text={turn.text} /> : <p>{turn.text}</p>}
              {turn.file && <span className="file-tag"><Icon name="clip" size={14} /> {turn.file}</span>}
              {turn.tools?.length > 0 && (
                <span className="tools-used">Checked: {turn.tools.join(', ')}</span>
              )}
            </div>
          ))}
          {busy && (
            <div className="bubble assistant typing" aria-label="Thinking">
              <span /><span /><span />
            </div>
          )}
          <div ref={bottom} />
        </div>

        {notice && <p className="alert small" role="alert">{notice}</p>}
        <form className="composer" onSubmit={(event) => { event.preventDefault(); send() }}>
          {file && (
            <span className="file-tag removable">
              <Icon name="clip" size={14} /> {file.name}
              <button type="button" onClick={() => setFile(null)} aria-label="Remove file">
                <Icon name="close" size={14} />
              </button>
            </span>
          )}
          <div className="composer-row">
            <button type="button" className="icon-button" onClick={() => fileInput.current.click()}
              title="Attach a data file" aria-label="Attach a data file">
              <Icon name="clip" />
            </button>
            <input ref={fileInput} type="file" accept={FILE_TYPES} hidden onChange={pickFile} />
            <textarea
              rows={1}
              value={message}
              placeholder={listening ? 'Listening…' : `Message ${card?.name ?? 'the agent'}`}
              onChange={(event) => setMessage(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  send()
                }
              }}
              aria-label="Your message"
            />
            <button type="button" className={listening ? 'icon-button listening' : 'icon-button'}
              onClick={toggleVoice} title="Speak your question" aria-label="Speak your question"
              aria-pressed={listening}>
              <Icon name="mic" />
            </button>
            <button type="submit" className="send" disabled={busy} aria-label="Send">
              <Icon name="send" />
            </button>
          </div>
          <small className="muted">
            Enter to send, Shift + Enter for a new line. Attach CSV, TXT or JSON files up to 200 KB.
          </small>
        </form>
      </section>
    </div>
  )
}
