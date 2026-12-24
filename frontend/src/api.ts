type Parser<T> = (value: unknown) => T
function invalid(): never {
  throw new Error('Invalid response from the data service.')
}
const str = (v: unknown) => (typeof v === 'string' ? v : invalid())
const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : invalid())
const count = (v: unknown) => (Number.isSafeInteger(v) && num(v) >= 0 ? num(v) : invalid())
const date = (v: unknown) =>
  /^\d{4}-\d\d-\d\d$/.test(str(v)) &&
  Number.isFinite(Date.parse(str(v))) &&
  new Date(str(v)).toISOString().startsWith(str(v))
    ? str(v)
    : invalid()
const time = (v: unknown) =>
  /T.*(Z|[+-]\d\d:\d\d)$/.test(str(v)) && Number.isFinite(Date.parse(str(v))) ? str(v) : invalid()
const optional =
  <T>(parse: Parser<T>) =>
  (v: unknown) =>
    v == null ? null : parse(v)
const list =
  <T>(parse: Parser<T>) =>
  (v: unknown) =>
    Array.isArray(v) ? v.map(parse) : invalid()
const choice =
  <const T extends string[]>(...values: T) =>
  (v: unknown) =>
    values.includes(str(v)) ? (v as T[number]) : invalid()
function record(v: unknown) {
  return v && typeof v === 'object' && !Array.isArray(v)
    ? (v as Record<string, unknown>)
    : invalid()
}
function shape<T extends Record<string, Parser<unknown>>>(fields: T) {
  return (value: unknown) => {
    const obj = record(value)
    return Object.fromEntries(
      Object.entries(fields).map(([key, parse]) => [key, parse(obj[key])]),
    ) as { [K in keyof T]: ReturnType<T[K]> }
  }
}
const coord = (max: number) => (v: unknown) => (Math.abs(num(v)) <= max ? num(v) : invalid())
const coordinates = { latitude: coord(90), longitude: coord(180) }
const location = list(
  shape({
    ...coordinates,
    identifier: str,
    display_name: str,
    country: optional(str),
    attribution: str,
  }),
)
const day = shape({
  date,
  temperature_min: num,
  temperature_max: num,
  precipitation: num,
  weather_code: count,
})
const weather = shape({
  ...coordinates,
  source_timestamp: time,
  timezone: str,
  units: shape({ temperature: str, humidity: str, wind_speed: str, precipitation: str }),
  current: shape({
    temperature: num,
    humidity: num,
    wind_speed: num,
    precipitation: num,
    weather_code: count,
  }),
  forecast: (v: unknown) => (Array.isArray(v) && v.length === 7 ? list(day)(v) : invalid()),
})
const code = (v: unknown) => (/^[A-Z]{3}$/.test(str(v)) ? str(v) : invalid())
const currency = list(
  shape({
    base: code,
    quote: code,
    effective_date: date,
    rate: (v: unknown) => (num(v) > 0 ? num(v) : invalid()),
  }),
)
const research = list(
  shape({
    title: str,
    authors: list(str),
    publication_date: optional(date),
    publication_year: optional(count),
    doi: optional(str),
    provider_ids: record,
    links: list(str),
    citations: list(shape({ provider: choice('openalex', 'crossref'), count })),
  }),
)
const github = shape({
  ranking: choice('total_stars_desc'),
  creation_window_days: count,
  minimum_stars_exclusive: count,
  incomplete_results: (v: unknown) => (typeof v === 'boolean' ? v : invalid()),
  repositories: list(
    shape({
      full_name: str,
      url: str,
      description: optional(str),
      language: optional(str),
      stars: count,
      forks: count,
      created_at: time,
      updated_at: optional(time),
      pushed_at: optional(time),
    }),
  ),
})
export const schemas = { location, weather, currency, history: currency, research, github }
export type Key = keyof typeof schemas
export type Data<K extends Key> = ReturnType<(typeof schemas)[K]>
const meta = shape({
  sources: list(choice('nominatim', 'open-meteo', 'frankfurter', 'openalex', 'crossref', 'github')),
  fetched_at: optional(time),
  source_time: optional((v: unknown) => (str(v).includes('T') ? time(v) : date(v))),
  cache_status: choice('hit', 'miss', 'none', 'stale'),
  attribution: list(str),
  age_seconds: optional(num),
  degradation_reason: optional(str),
})
const status = choice('fresh', 'empty', 'stale', 'selection_required', 'unavailable')
export type Result<K extends Key> = {
  status: ReturnType<typeof status>
  meta: ReturnType<typeof meta>
  data: Data<K> | null
  error: string | null
}
export function parse<K extends Key>(key: K, value: unknown): Result<K> {
  const obj = record(value),
    state = status(obj.status),
    info = meta(obj.meta)
  const data = obj.data == null ? null : (schemas[key](obj.data) as Data<K>)
  const error = obj.error == null ? null : shape({ code: str, message: str })(obj.error).code
  if (state === 'unavailable' ? data !== null || !error : state !== 'empty' && data === null)
    invalid()
  if (
    state === 'selection_required' &&
    (key !== 'location' || !Array.isArray(data) || !data.length)
  )
    invalid()
  if (
    (state === 'stale' || info.cache_status === 'stale') &&
    (info.age_seconds === null || info.age_seconds < 0 || !info.degradation_reason)
  )
    invalid()
  if ((state === 'fresh' || state === 'stale') && Array.isArray(data) && !data.length) invalid()
  if (data && key === 'github') {
    const repos = data as Data<'github'>
    if (repos.creation_window_days !== 30 || repos.minimum_stars_exclusive !== 10) invalid()
  }
  return { status: state, meta: info, data, error }
}

export function safeLink(raw: string, repo?: string) {
  try {
    const url = new URL(raw)
    if (url.protocol !== 'https:' || url.username || url.password || url.port) return
    if (repo !== undefined)
      return url.hostname === 'github.com' &&
        url.pathname === '/' + repo &&
        !url.search &&
        !url.hash
        ? url.href
        : undefined
    if (['doi.org', 'openalex.org', 'api.crossref.org'].includes(url.hostname)) return url.href
  } catch {
    return
  }
}
export const paths = {
  dashboard: 'dashboard',
  location: 'location/search',
  weather: 'weather',
  currency: 'currency',
  history: 'currency/history',
  research: 'research',
  github: 'github/trending',
}
export type Params = Record<string, string | string[]>
let blockedUntil = 0
export async function request(
  key: keyof typeof paths,
  params: Params,
  signal: AbortSignal,
): Promise<Record<string, unknown>> {
  const remaining = () => Math.ceil((blockedUntil - Date.now()) / 1000)
  const limited = () => new Error('Request limit reached. Try again in ' + remaining() + ' s.')
  if (remaining() > 0) throw limited()
  const query = new URLSearchParams()
  for (const [name, value] of Object.entries(params))
    for (const item of [value].flat()) query.append(name, item)
  const timeout = AbortSignal.timeout(key === 'dashboard' ? 4000 : 9500)
  try {
    const response = await fetch('/api/v1/' + paths[key] + '?' + query, {
      signal: AbortSignal.any([signal, timeout]),
    })
    if (response.status === 429) {
      const retry = Number(response.headers.get('Retry-After'))
      blockedUntil = Math.max(
        blockedUntil,
        Date.now() + 1000 * (Number.isSafeInteger(retry) && retry > 0 ? retry : 60),
      )
      throw limited()
    }
    if (response.status === 422)
      throw new Error('Check your inputs, including supported currencies and dates.')
    if (!response.ok && response.status !== 503)
      throw new Error('Service unavailable. Try again later.')
    return record(await response.json())
  } catch (e) {
    if (signal.aborted) throw signal.reason
    if (timeout.aborted) throw new Error('Request timed out. Try again.')
    if (e instanceof TypeError || e instanceof SyntaxError)
      throw new Error('Cannot reach the data service. Check the backend.')
    throw e
  }
}
