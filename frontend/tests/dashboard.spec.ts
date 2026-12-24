import { test, expect, type Page } from '@playwright/test'
import { dashboard, history, place, fresh } from './fixtures'

async function mock(page: Page, body: unknown = dashboard, status = 200) {
  await page.route('**/api/v1/**', (r) => r.fulfill({ json: body, status }))
}
async function ready(page: Page) {
  await page.goto('/')
  await expect(page.locator('.fresh')).toHaveCount(4)
  await expect(page.getByText(place.display_name)).toBeVisible()
  await expect(page.locator('.forecast time')).toHaveCount(7)
  await expect(page.locator('.rate')).toHaveCount(2)
  await expect(page.locator('#research article')).toBeVisible()
  await expect(page.locator('#github article')).toBeVisible()
}
for (const [name, width, height] of [
  ['desktop', 1440, 1050],
  ['tablet', 768, 1024],
  ['mobile', 390, 844],
] as const) {
  test(name + ' dashboard', async ({ page }) => {
    await page.setViewportSize({ width, height })
    await mock(page)
    await ready(page)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Overview')
    await expect(page.getByText('25.5°C')).toBeVisible()
    await expect(page.getByText('★ 150 stars')).toBeVisible()
    await expect(page.getByText('OpenAlex · 19 citations')).toBeVisible()
    await expect(page.getByText('Effective 2026-12-22')).toHaveCount(2)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    )
    expect(
      await page
        .locator('input')
        .evaluateAll((nodes) => nodes.every((n) => (n as HTMLInputElement).labels?.length)),
    ).toBe(true)
    await page.screenshot({ path: '.local/' + name + '.png', fullPage: true })
    await page.keyboard.press('Tab')
    await expect(page.locator('.brand')).toBeFocused()
    await page.getByText('Daily conditions and precipitation').click()
    await expect(page.locator('.daily time')).toHaveCount(7)
  })
}
test('explicit geocoding and coordinate selection', async ({ page }) => {
  const calls: URL[] = []
  await page.route('**/api/v1/**', (r) => {
    const url = new URL(r.request().url())
    calls.push(url)
    return r.fulfill({
      json: url.pathname.endsWith('search')
        ? {
            ...dashboard.location,
            status: 'selection_required',
            data: [place, { ...place, identifier: '2', display_name: 'Second city', latitude: 15 }],
          }
        : url.pathname.endsWith('weather')
          ? dashboard.weather
          : dashboard,
    })
  })
  await ready(page)
  await page.getByLabel('City', { exact: true }).fill('Example')
  await page.getByLabel('Country').fill('in')
  expect(calls).toHaveLength(1)
  await page.getByText('Find city').click()
  await expect(page.getByText('Choose a location', { exact: true })).toBeVisible()
  expect(calls[1].searchParams.get('country_code')).toBe('IN')
  expect(calls).toHaveLength(2)
  await page.getByRole('button', { name: /Second city/ }).click()
  await expect(page.locator('.forecast time')).toHaveCount(7)
  expect(calls[2].searchParams.get('lat')).toBe('15')
})
test('history leaves unobserved days disconnected', async ({ page }) => {
  await mock(page)
  await page.route('**/currency/history?*', (r) => r.fulfill({ json: history }))
  await ready(page)
  await page.getByText('Plot rates').click()
  await expect(page.locator('.chart circle')).toHaveCount(4)
  await expect(page.locator('.chart line')).toHaveCount(2)
  await page.locator('.chart').screenshot({ path: '.local/history.png' })
  await page.getByText('Observed rates (4)').click()
  await expect(page.getByText('2026-12-21 · 0.0115')).toBeVisible()
})
test('stale, empty, unavailable and malformed modules stay independent', async ({ page }) => {
  await mock(page, {
    ...dashboard,
    weather: {
      ...dashboard.weather,
      status: 'stale',
      meta: {
        ...dashboard.weather.meta,
        cache_status: 'stale',
        age_seconds: 1800,
        degradation_reason: 'PROVIDER_TIMEOUT',
      },
    },
    research: { ...dashboard.research, status: 'empty', data: [] },
    github: {
      ...dashboard.github,
      status: 'unavailable',
      data: null,
      error: { code: 'PROVIDER_TIMEOUT', message: 'Unavailable' },
    },
    currency: { ...dashboard.currency, data: [{}] },
  })
  await page.goto('/')
  await expect(page.getByText(/1800 s ago/)).toBeVisible()
  await expect(page.getByText(/No papers/)).toBeVisible()
  await expect(page.getByText(/Data unavailable/)).toBeVisible()
  await expect(page.getByText(/Invalid response/)).toBeVisible()
  await expect(page.getByText('25.5°C')).toBeVisible()
})
test('independent counts, unsafe links and literal text', async ({ page }) => {
  const item = {
    title: '<img src=x onerror=alert(1)>',
    authors: [],
    links: ['javascript:alert(1)'],
    provider_ids: {},
    citations: [
      { provider: 'crossref', count: 0 },
      { provider: 'openalex', count: 3 },
    ],
  }
  await mock(page, { ...dashboard, research: fresh('crossref', [item], 'Crossref') })
  await page.goto('/')
  await expect(page.getByText(item.title)).toBeVisible()
  await expect(page.locator('article img,#research a')).toHaveCount(0)
  await expect(page.getByText('Crossref · 0 citations')).toBeVisible()
  await expect(page.getByText('OpenAlex · 3 citations')).toBeVisible()
})
test('manual actions, loading and validation errors', async ({ page }) => {
  await mock(page)
  await ready(page)
  await page.route('**/api/v1/research?*', async (r) => {
    await new Promise((resolve) => setTimeout(resolve, 400))
    await r.fulfill({ json: { ...dashboard.research, status: 'empty', data: [] } })
  })
  await page.getByText('Search papers').click()
  await expect(page.locator('#research .loading')).toBeVisible()
  await expect(page.getByText(/No papers/)).toBeVisible()
  await page.route('**/api/v1/currency?*', (r) => r.fulfill({ status: 422 }))
  await page.getByLabel('Base', { exact: true }).fill('ZZZ')
  await page.getByText('Get rates').click()
  await expect(page.getByText(/Check your inputs/)).toBeVisible()
  const refreshed = page.waitForRequest('**/api/v1/dashboard*')
  await page.getByText('Refresh all').click()
  expect((await refreshed).url()).not.toContain('ZZZ')
  await expect(page.locator('.rate')).toHaveCount(2)
  await expect(page.getByText('25.5°C')).toBeVisible()
})
test('navigation to usable dashboard', async ({ browser }) => {
  test.setTimeout(90000)
  const cold: number[] = [],
    warm: number[] = []
  for (let i = 0; i < 6; i++) {
    const page = await browser.newPage()
    await mock(page)
    for (const sample of [cold, warm]) {
      await ready(page)
      sample.push(await page.evaluate(() => performance.now()))
    }
    await page.close()
  }
  for (const sample of [cold, warm]) {
    sample.sort((a, b) => a - b)
    console.log(sample === cold ? 'new page' : 'repeat', sample, 'p50', sample[2], 'p95', sample[5])
  }
})

test('disabled provider dashboard is honest on HTTP 503', async ({ page }) => {
  const disabled = Object.fromEntries(
    Object.entries(dashboard).map(([key, value]) => [
      key,
      typeof value === 'string'
        ? value
        : {
            ...value,
            status: 'unavailable',
            data: null,
            meta: { ...value.meta, cache_status: 'none', fetched_at: null, attribution: [] },
            error: { code: 'DATA_SERVICE_NOT_READY', message: 'Data unavailable.' },
          },
    ]),
  )
  await mock(page, disabled, 503)
  await page.goto('/')
  await expect(page.getByText('Provider access is disabled.')).toHaveCount(5)
  await expect(page.locator('.fresh')).toHaveCount(0)
})
test('GitHub refresh shows incomplete results and rejects off-site repository links', async ({
  page,
}) => {
  await mock(page)
  await ready(page)
  const data = dashboard.github.data as { repositories: Record<string, unknown>[] }
  await page.route('**/github/trending*', (route) =>
    route.fulfill({
      json: {
        ...dashboard.github,
        data: {
          ...data,
          incomplete_results: true,
          repositories: [{ ...data.repositories[0], url: 'https://example.invalid' }],
        },
      },
    }),
  )
  await page.getByText('Refresh repositories').click()
  await expect(page.getByText(/incomplete results/)).toBeVisible()
  await expect(page.locator('#github article a')).toHaveCount(0)
})
