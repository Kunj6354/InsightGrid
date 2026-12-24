const instant = '2026-12-22T12:00:00Z'
export const place = {
  identifier: 'fixture:1',
  display_name: 'Vadodara, Gujarat, India',
  country: 'India',
  latitude: 22.3,
  longitude: 73.2,
  attribution: '© OpenStreetMap contributors',
}
export const rate = { base: 'INR', quote: 'USD', rate: 0.012, effective_date: '2026-12-22' }
export function fresh(source: string, data: unknown, credit: string) {
  return {
    status: 'fresh',
    data,
    error: null,
    meta: {
      sources: [source],
      attribution: [credit],
      fetched_at: instant,
      cache_status: 'hit',
      source_time: null,
      age_seconds: null,
      degradation_reason: null,
    },
  }
}
export const dashboard = {
  request_id: '3218b323-00dc-43d4-b620-508e0aa39f89',
  generated_at: instant,
  location: fresh('nominatim', [place], place.attribution),
  weather: fresh(
    'open-meteo',
    {
      latitude: 22.3,
      longitude: 73.2,
      timezone: 'GMT',
      source_timestamp: instant,
      units: { temperature: '°C', wind_speed: 'km/h', precipitation: 'mm', humidity: '%' },
      current: {
        temperature: 25.5,
        humidity: 55,
        precipitation: 0,
        wind_speed: 12.4,
        weather_code: 2,
      },
      forecast: [28, 29, 31, 30, 26, 27, 29].map((t, i) => ({
        date: '2026-12-' + (22 + i),
        temperature_max: t,
        temperature_min: t - 10,
        precipitation: 0,
        weather_code: 1,
      })),
    },
    'Weather data: Open-Meteo, CC BY 4.0; normalized by InsightGrid',
  ),
  currency: fresh(
    'frankfurter',
    [rate, { ...rate, quote: 'EUR', rate: 0.011 }],
    'Exchange reference rates: Frankfurter',
  ),
  research: fresh(
    'openalex',
    [
      {
        title: 'Learning from sparse observations in dynamic networks',
        authors: ['Example Researcher'],
        publication_year: 2025,
        publication_date: null,
        doi: '10.99999/example',
        provider_ids: { openalex: 'W1' },
        links: ['https://openalex.org/W1'],
        citations: [{ provider: 'openalex', count: 19 }],
      },
    ],
    'Scholarly metadata: OpenAlex (CC0)',
  ),
  github: fresh(
    'github',
    {
      repositories: [
        {
          full_name: 'example/signal-kit',
          url: 'https://github.com/example/signal-kit',
          description: 'A toolkit for visualizing time series.',
          language: 'TypeScript',
          stars: 150,
          forks: 12,
          created_at: instant,
          updated_at: instant,
          pushed_at: null,
        },
      ],
      ranking: 'total_stars_desc',
      creation_window_days: 30,
      minimum_stars_exclusive: 10,
      incomplete_results: false,
    },
    'Repository metadata: GitHub REST API',
  ),
}
export const history = fresh(
  'frankfurter',
  [18, 19, 21, 22].map((day, i) => ({
    ...rate,
    effective_date: '2026-12-' + day,
    rate: [0.011, 0.012, 0.0115, 0.012][i],
  })),
  'Exchange reference rates: Frankfurter',
)
