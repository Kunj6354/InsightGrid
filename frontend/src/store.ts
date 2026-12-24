import { useEffect, useRef, useState } from 'react'
import { parse, request, type Key, type Params, type Result } from './api'

export type State<K extends Key> = Result<K> | string | undefined
type Store = { [K in Key]?: State<K> }
const modules = ['location', 'weather', 'currency', 'research', 'github'] as const
const message = (e: unknown) => (e instanceof Error ? e.message : 'Request failed.')

export function useDashboard() {
  const [store, set] = useState<Store>({})
  const active = useRef(new Map<Key, AbortController>())
  const defaults = useRef<Partial<Record<Key, Params>>>({})
  function stop(key: Key) {
    const jobs = active.current,
      old = jobs.get(key)
    jobs.delete(key)
    if (old && !Array.from(jobs.values()).includes(old)) old.abort()
  }
  function reset(key: Key) {
    stop(key)
    set((s) => ({ ...s, [key]: undefined }))
  }
  async function load(key: Key | 'dashboard', params: Params = {}) {
    const keys = key === 'dashboard' ? modules : [key]
    const controller = new AbortController()
    for (const k of keys) {
      reset(k)
      active.current.set(k, controller)
    }
    if (key !== 'dashboard' && key !== 'currency') defaults.current[key] = params
    function publish(k: Key, value: State<Key>) {
      if (active.current.get(k) !== controller) return
      active.current.delete(k)
      if (key === 'currency' && typeof value === 'object' && value.status !== 'unavailable')
        defaults.current.currency = params
      set((s) => ({ ...s, [k]: value }))
    }
    try {
      const body = await request(key, params, controller.signal)
      for (const k of keys) {
        try {
          publish(k, parse(k, key === 'dashboard' ? body[k] : body))
        } catch (e) {
          publish(k, message(e))
        }
      }
    } catch (e) {
      for (const k of keys) publish(k, message(e))
    }
  }
  useEffect(() => {
    void load('dashboard')
    return () => {
      for (const k of active.current.keys()) stop(k)
    }
  }, [])
  function refresh() {
    const saved = defaults.current
    if (!saved.location && !saved.weather) {
      void load('dashboard', { ...saved.currency, topic: saved.research?.q ?? 'machine learning' })
    } else {
      for (const k of ['currency', 'research', 'github'] as const) void load(k, saved[k])
      if (saved.weather) void load('weather', saved.weather)
      else if (saved.location) void load('location', saved.location)
    }
    if (saved.history) void load('history', saved.history)
  }
  function clear(k: Key) {
    reset(k)
    delete defaults.current[k]
  }
  return { store, load, clear, refresh }
}
export type Dashboard = ReturnType<typeof useDashboard>
