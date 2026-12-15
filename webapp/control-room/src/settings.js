// Personal preferences, kept in this browser: AI mode and appearance.
import { useEffect, useState } from 'react'
import { remember } from './api.js'

const DEFAULTS = { mode: 'practice', theme: 'system' }

function load() {
  try {
    return { ...DEFAULTS, ...JSON.parse(remember.get('controlRoom.settings') || '{}') }
  } catch {
    return DEFAULTS
  }
}

export function useSettings() {
  const [settings, setSettings] = useState(load)

  useEffect(() => {
    remember.set('controlRoom.settings', JSON.stringify(settings))
    const root = document.documentElement
    if (settings.theme === 'system') root.removeAttribute('data-theme')
    else root.setAttribute('data-theme', settings.theme)
  }, [settings])

  const update = (changes) => setSettings((current) => ({ ...current, ...changes }))
  return [settings, update]
}
