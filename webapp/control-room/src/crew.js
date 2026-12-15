// The crew members as the screen shows them, and helpers that read a run's events.

export const CREW = [
  { id: 'supplier', name: 'Supplier', job: 'Late orders and other suppliers' },
  { id: 'inventory', name: 'Inventory', job: 'Stock in every warehouse' },
  { id: 'production', name: 'Production', job: 'Schedule and machines' },
  { id: 'logistics', name: 'Logistics', job: 'Customer deliveries' },
  { id: 'quality', name: 'Quality', job: 'Defects and supplier quality' },
  { id: 'risk', name: 'Risk', job: 'Final check before you decide' },
]

export function crewStatus(run) {
  const status = Object.fromEntries(CREW.map((member) => [member.id, 'waiting']))
  if (!run) return status
  for (const event of run.events) {
    if (event.type === 'agent_report') status[event.agent] = 'done'
    if (event.type === 'agent_failed') status[event.agent] = 'failed'
  }
  const lastRoute = [...run.events].reverse().find((event) => event.type === 'route')
  if (run.working && lastRoute && status[lastRoute.to] === 'waiting') {
    status[lastRoute.to] = 'working'
  }
  return status
}

export function findEvent(run, type) {
  return run?.events.find((event) => event.type === type)
}

export const STATUS_TEXT = {
  STARTING: 'Starting',
  INVESTIGATING: 'Crew is investigating',
  AWAITING_APPROVAL: 'Waiting for your decision',
  MITIGATED: 'Action taken, waiting for it to arrive',
  RESOLVED: 'Resolved',
  REJECTED: 'Rejected, nothing changed',
  INVALID_DECISION: 'Decision refused, nothing changed',
  REPLAN_NEEDED: 'Facts changed, nothing changed, needs a new plan',
  ESCALATED: 'Handed to a person to review',
  NO_DISRUPTION: 'No supply problem found',
}

export function rupees(value) {
  return `₹${Math.round(value).toLocaleString('en-IN')}`
}
