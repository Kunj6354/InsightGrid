import type { ReactNode } from 'react'
import { safeLink, type Data, type Key } from './api'
import type { State } from './store'

export const clock = (s: string) =>
  new Date(s).toISOString().slice(0, 16).replace('T', ' ') + ' UTC'
export function Link({
  href,
  children,
  repo,
}: {
  href: string
  children: ReactNode
  repo?: string
}) {
  const url = safeLink(href, repo)
  return url ? (
    <a href={url} target="_blank" rel="noopener noreferrer">
      {children} ↗
    </a>
  ) : (
    <>{children}</>
  )
}
export function Badge<K extends Key>({ state }: { state: State<K> }) {
  const label = !state ? 'loading' : typeof state === 'string' ? 'unavailable' : state.status
  return (
    <span role="status" className={'badge ' + label}>
      {label.replace('_', ' ')}
    </span>
  )
}
export function Panel<K extends Key>({
  state,
  children,
  empty = 'No results found.',
}: {
  state: State<K>
  children: (data: Data<K>) => ReactNode
  empty?: string
}) {
  if (!state) return <p role="status">Loading…</p>
  if (typeof state === 'string') return <p role="alert">{state}</p>
  const { data, status, meta, error } = state
  return (
    <>
      {status === 'unavailable' ? (
        <p role="alert">
          {error === 'DATA_SERVICE_NOT_READY'
            ? 'Provider access is disabled.'
            : error === 'LOCATION_UNRESOLVED'
              ? 'Resolve a location to see the forecast.'
              : 'Data unavailable. Try again later.'}
        </p>
      ) : status === 'empty' ? (
        <p>{empty}</p>
      ) : (
        data && children(data)
      )}
      <footer>
        {meta.degradation_reason && (
          <strong>
            Cached {Math.floor(meta.age_seconds ?? 0)} s ago · {meta.degradation_reason}
          </strong>
        )}
        <div>
          {meta.attribution.length
            ? meta.attribution.map((a) =>
                a.startsWith('https://www.openstreetmap.org/') ? (
                  <a key={a} href="https://www.openstreetmap.org/copyright">
                    {' '}
                    ODbL
                  </a>
                ) : (
                  <span key={a}>{a} </span>
                ),
              )
            : meta.sources.join(' · ')}
        </div>
        {meta.source_time && (
          <span>
            Source {meta.source_time.includes('T') ? clock(meta.source_time) : meta.source_time}{' '}
            /{' '}
          </span>
        )}
        {meta.fetched_at && <>Retrieved {clock(meta.fetched_at)} · </>}Cache {meta.cache_status}
      </footer>
    </>
  )
}
const icons = {
  weather: 'M6 18a4 4 0 0 1 0-8 6 6 0 0 1 11.7 1.5A3.3 3.3 0 1 1 18 18Z',
  currency: 'M3 7h17l-4-4M21 17H4l4 4',
  research: 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  github: 'M7 7l-5 5 5 5m10-10 5 5-5 5M14 3l-4 18',
  refresh: 'M20 10A8 8 0 1 0 19 17M20 4v6h-6',
}
export function Icon({ name }: { name: keyof typeof icons }) {
  return (
    <svg
      aria-hidden="true"
      width="21"
      height="21"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={icons[name]} />
    </svg>
  )
}
