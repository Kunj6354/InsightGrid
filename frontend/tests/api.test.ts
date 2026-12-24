import { test, expect, vi, afterEach } from 'vitest'
import { parse, request, safeLink } from '../src/api'
import { dashboard, history } from './fixtures'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})
test.each(['weather', 'currency', 'location', 'research', 'github'] as const)(
  'accepts %s',
  (key) => {
    expect(parse(key, dashboard[key]).status).toBe('fresh')
  },
)
test('requires stale evidence', () => {
  expect(() => parse('history', { ...history, status: 'stale' })).toThrow()
})
test.each([0, -1, Infinity, NaN])('rejects invalid rate %s', (rate) => {
  expect(() =>
    parse('currency', {
      ...history,
      data: [{ rate, base: 'USD', quote: 'EUR', effective_date: '2025-01-01' }],
    }),
  ).toThrow()
})
test.each([
  'javascript:alert(1)',
  'https://doi.org.evil.com',
  'https://foo@doi.org',
  'http://openalex.org',
  'data:text/html,x',
])('blocks %s', (url) => {
  expect(safeLink(url)).toBeUndefined()
})
test('checks repository identity', () => {
  expect(safeLink('https://github.com/a/b', 'c/d')).toBeUndefined()
  expect(safeLink('https://github.com/a/b', 'a/b')).toBeTruthy()
})
test('repeats quote keys and reads 503 envelopes', async () => {
  const fetch = vi.fn(async () => Response.json({ status: 'unavailable' }, { status: 503 }))
  vi.stubGlobal('fetch', fetch)
  expect(
    await request('currency', { quotes: ['GBP', 'JPY'] }, new AbortController().signal),
  ).toEqual({ status: 'unavailable' })
  expect(fetch).toHaveBeenCalledWith('/api/v1/currency?quotes=GBP&quotes=JPY', expect.anything())
})
test('cancels pending requests', async () => {
  vi.stubGlobal(
    'fetch',
    (_: string, { signal }: { signal: AbortSignal }) =>
      new Promise((_, reject) => (signal.onabort = () => reject(signal.reason))),
  )
  const c = new AbortController(),
    result = request('dashboard', {}, c.signal)
  c.abort()
  await expect(result).rejects.toMatchObject({ name: 'AbortError' })
})
test('handles connection errors', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new TypeError('private')
  })
  await expect(request('dashboard', {}, new AbortController().signal)).rejects.toThrow(
    'Cannot reach',
  )
})
test('enforces Retry-After across endpoints', async () => {
  vi.useFakeTimers()
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response('', { status: 429, headers: { 'Retry-After': '5' } }))
    .mockResolvedValue(Response.json({}))
  vi.stubGlobal('fetch', fetch)
  const signal = new AbortController().signal
  await expect(request('weather', {}, signal)).rejects.toThrow('5 s')
  await expect(request('currency', {}, signal)).rejects.toThrow('5 s')
  expect(fetch).toHaveBeenCalledTimes(1)
  vi.advanceTimersByTime(5001)
  await request('currency', {}, signal)
  expect(fetch).toHaveBeenCalledTimes(2)
})
