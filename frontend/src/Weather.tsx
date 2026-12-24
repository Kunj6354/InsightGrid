import { useEffect, useState } from 'react'
import type { Data } from './api'
import { Badge, clock, Icon, Panel } from './common'
import type { Dashboard } from './store'

type Place = Data<'location'>[number]
const conditions: Record<number, string> = {
  0: 'Clear sky',
  1: 'Mainly clear',
  2: 'Partly cloudy',
  3: 'Overcast',
  45: 'Fog',
  48: 'Rime fog',
  51: 'Light drizzle',
  53: 'Drizzle',
  55: 'Heavy drizzle',
  56: 'Freezing drizzle',
  57: 'Freezing drizzle',
  61: 'Light rain',
  63: 'Rain',
  65: 'Heavy rain',
  66: 'Freezing rain',
  67: 'Freezing rain',
  71: 'Light snow',
  73: 'Snow',
  75: 'Heavy snow',
  77: 'Snow grains',
  80: 'Rain showers',
  81: 'Rain showers',
  82: 'Heavy showers',
  85: 'Snow showers',
  86: 'Snow showers',
  95: 'Thunderstorm',
  96: 'Storm with hail',
  99: 'Storm with hail',
}
function Forecast({ data }: { data: Data<'weather'> }) {
  const { current: c, units: u, forecast } = data
  const low = Math.min(...forecast.map((d) => d.temperature_min)),
    high = Math.max(...forecast.map((d) => d.temperature_max))
  const y = (t: number) => 60 - (52 * (t - low)) / (high - low || 1)
  return (
    <>
      <div className="conditions">
        <div>
          <div className="reading">
            {c.weather_code <= 3 && (
              <svg aria-hidden="true" viewBox="0 0 64 56" width="52" height="48">
                {c.weather_code < 3 && (
                  <g stroke="#ffc965" strokeWidth="3" strokeLinecap="round">
                    <circle cx="24" cy="23" r="12" fill="#ffc965" />
                    {[0, 45, 90, 135, 180, 225, 270, 315].map((a) => (
                      <path key={a} transform={'rotate(' + a + ' 24 23)'} d="M24 2v4" />
                    ))}
                  </g>
                )}
                {c.weather_code > 0 && (
                  <path
                    fill="#a7d6ff"
                    d="M18 52a10 10 0 0 1 0-20 15 15 0 0 1 29-2 11 11 0 1 1 3 22Z"
                  />
                )}
              </svg>
            )}
            <b className="temperature">
              {c.temperature}
              {u.temperature}
            </b>
          </div>
          <div>{conditions[c.weather_code] ?? 'WMO ' + c.weather_code}</div>
        </div>
        <dl>
          {[
            ['Humidity', c.humidity + u.humidity],
            ['Wind', c.wind_speed + ' ' + u.wind_speed],
            ['Precipitation', c.precipitation + ' ' + u.precipitation],
          ].map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </div>
      <small>Observed {clock(data.source_timestamp)}</small>
      <h3>
        7-day forecast <small>High / Low · {u.temperature}</small>
      </h3>
      <div className="forecast">
        {forecast.map((d) => (
          <div key={d.date}>
            <time dateTime={d.date}>
              {new Date(d.date).toLocaleDateString('en', { weekday: 'short', timeZone: 'UTC' })}
            </time>
            <small>{d.date.slice(5)}</small>
            <b>{d.temperature_max}°</b>
            <svg width="16" height="68" aria-hidden="true">
              <line
                x1="8"
                x2="8"
                y1={y(d.temperature_min)}
                y2={y(d.temperature_max)}
                stroke="#54c6ed"
                strokeWidth="7"
                strokeLinecap="round"
              />
            </svg>
            <small>{d.temperature_min}°</small>
          </div>
        ))}
      </div>
      <details className="daily">
        <summary>Daily conditions and precipitation</summary>
        {forecast.map((d) => (
          <div key={d.date}>
            <time>{d.date}</time>{' '}
            <span>{conditions[d.weather_code] ?? 'WMO ' + d.weather_code}</span>{' '}
            <b>
              {d.precipitation} {u.precipitation}
            </b>
          </div>
        ))}
      </details>
    </>
  )
}

export function Weather({ app }: { app: Dashboard }) {
  const { location, weather } = app.store
  const [city, setCity] = useState('Vadodara'),
    [country, setCountry] = useState('')
  const [chosen, choose] = useState<Place>()
  const [searched, setSearched] = useState(false)
  function select(p: Place) {
    choose(p)
    void app.load('weather', { lat: String(p.latitude), lon: String(p.longitude) })
  }
  useEffect(() => {
    if (
      searched &&
      typeof location === 'object' &&
      location.data?.length === 1 &&
      location.status !== 'selection_required'
    )
      select(location.data[0])
  }, [location, searched])
  const waiting =
    !chosen &&
    (searched || (typeof location === 'object' && location.status === 'selection_required'))
  return (
    <section id="weather">
      <h2>
        <Icon name="weather" />
        Weather <Badge state={waiting ? location : weather} />
      </h2>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          setSearched(true)
          choose(undefined)
          app.clear('weather')
          void app.load('location', {
            q: city.trim(),
            ...(country ? { country_code: country } : {}),
          })
        }}
      >
        <label>
          City
          <input
            required
            pattern=".*\S.*"
            maxLength={120}
            value={city}
            onChange={(e) => setCity(e.target.value)}
          />
        </label>
        <label className="short">
          Country
          <input
            placeholder="ISO 2"
            pattern="[A-Za-z]{2}"
            maxLength={2}
            value={country}
            onChange={(e) => setCountry(e.target.value.toUpperCase())}
          />
        </label>
        <button>Find city</button>
      </form>
      <div className="place">
        {!waiting && typeof location === 'object' && (
          <small>
            Location /{' '}
            {chosen && location.status === 'selection_required' ? 'Selected' : location.status}
          </small>
        )}
        <Panel state={location} empty="No matching city. Try a different spelling or country.">
          {(places) => {
            const place =
              chosen ??
              (places.length === 1 &&
              typeof location === 'object' &&
              location.status !== 'selection_required'
                ? places[0]
                : undefined)
            return place ? (
              <div>
                <b>{place.display_name}</b>{' '}
                <small>
                  {place.latitude}, {place.longitude}
                </small>
              </div>
            ) : (
              <div>
                <h3>Choose a location</h3>
                {places.map((p) => (
                  <button key={p.identifier} onClick={() => select(p)}>
                    {p.display_name} · {p.latitude}, {p.longitude}
                  </button>
                ))}
              </div>
            )
          }}
        </Panel>
      </div>
      {!waiting && <Panel state={weather}>{(data) => <Forecast data={data} />}</Panel>}
    </section>
  )
}
