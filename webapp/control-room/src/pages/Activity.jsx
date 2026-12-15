import { useState } from 'react'
import { EmptyState, niceDate } from '../ui.jsx'

export default function Activity({ audit, refresh }) {
  const [search, setSearch] = useState('')
  const wanted = search.trim().toLowerCase()
  const rows = audit.filter((entry) =>
    !wanted || `${entry.actor} ${entry.action} ${entry.reference} ${entry.details}`.toLowerCase().includes(wanted))

  return (
    <section className="card">
      <div className="card-head">
        <div>
          <h3>Every change and decision</h3>
          <p className="muted small">Who did what, and when. Entries can't be edited from the app.</p>
        </div>
        <div className="actions">
          <input type="search" placeholder="Search the log" value={search}
            onChange={(e) => setSearch(e.target.value)} aria-label="Search the log" />
          <button onClick={refresh}>Refresh</button>
        </div>
      </div>
      {rows.length === 0 ? (
        <EmptyState title="Nothing here yet" text="Run the crew from Operations, and its steps will appear here." />
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Date</th><th>Who</th><th>What</th><th>About</th><th>Details</th></tr></thead>
            <tbody>
              {rows.map((entry) => (
                <tr key={entry.id}>
                  <td className="nowrap">{niceDate(entry.at_date)}</td>
                  <td>{entry.actor === 'manager-agent' ? 'Manager (AI crew)' : entry.actor}</td>
                  <td><strong>{entry.action.replaceAll('_', ' ').toLowerCase()}</strong></td>
                  <td>{entry.reference}</td>
                  <td className="details">{summary(entry.details)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function summary(details) {
  try {
    const data = JSON.parse(details)
    return Object.entries(data)
      .filter(([, value]) => typeof value !== 'object' || value === null)
      .slice(0, 4)
      .map(([key, value]) => `${key.replaceAll('_', ' ')}: ${value}`)
      .join(' · ')
  } catch {
    return details
  }
}
