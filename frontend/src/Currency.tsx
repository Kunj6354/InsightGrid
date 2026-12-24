import { useState } from 'react'
import type { Data } from './api'
import { Badge, Icon, Panel } from './common'
import type { Dashboard } from './store'

const day = 86400000
const iso = (offset: number) => new Date(Date.now() - offset * day).toISOString().slice(0, 10)
export function Chart({ rows }: { rows: Data<'history'> }) {
  const values = rows.map((r) => r.rate),
    min = Math.min(...values),
    max = Math.max(...values)
  const start = Date.parse(rows[0].effective_date)
  const span = Date.parse(rows.at(-1)!.effective_date) - start
  const points = rows.map((r) => ({
    x: span ? 6 + (388 * (Date.parse(r.effective_date) - start)) / span : 200,
    y: max === min ? 50 : 92 - (84 * (r.rate - min)) / (max - min),
  }))
  return (
    <div className="chart">
      <h3>
        {rows[0].base} / {rows[0].quote}{' '}
        <small>
          Range {min} – {max}
        </small>
      </h3>
      <svg viewBox="0 0 400 100" role="img" aria-label={rows[0].quote + ' daily reference rates'}>
        {points.map(({ x, y }, i) => (
          <g key={rows[i].effective_date}>
            {i > 0 &&
              Date.parse(rows[i].effective_date) - Date.parse(rows[i - 1].effective_date) ===
                day && (
                <line
                  x1={points[i - 1].x}
                  y1={points[i - 1].y}
                  x2={x}
                  y2={y}
                  stroke="currentColor"
                  strokeWidth="2"
                />
              )}
            <circle cx={x} cy={y} r="2.5" fill="currentColor">
              <title>
                {rows[i].effective_date}: {rows[i].rate}
              </title>
            </circle>
          </g>
        ))}
      </svg>
      <small>
        {rows[0].effective_date} — {rows.at(-1)!.effective_date}
      </small>
      <details>
        <summary>Observed rates ({rows.length})</summary>
        {rows.map((r) => (
          <div key={r.effective_date}>
            {r.effective_date} · {r.rate}
          </div>
        ))}
      </details>
    </div>
  )
}
export function Currency({ app }: { app: Dashboard }) {
  const { currency, history } = app.store
  const [base, setBase] = useState('INR'),
    [quotes, setQuotes] = useState('USD, EUR')
  const [start, setStart] = useState(iso(30)),
    [end, setEnd] = useState(iso(0))
  const [error, warn] = useState(''),
    [show, setShow] = useState(false)
  function submit(historical: boolean) {
    const codes = [...new Set(quotes.trim().split(/[,\s]+/))]
    if (
      !/^[A-Z]{3}$/.test(base) ||
      codes.length > 10 ||
      codes.includes(base) ||
      codes.some((q) => !/^[A-Z]{3}$/.test(q))
    ) {
      warn('Use three-letter codes and up to ten quotes excluding the base.')
      return
    }
    if (
      historical &&
      (!start ||
        !end ||
        end < start ||
        end > iso(0) ||
        Date.parse(end) - Date.parse(start) > 365 * day)
    ) {
      warn('Choose 1–366 days ending no later than today.')
      return
    }
    warn('')
    if (historical) {
      setShow(true)
      void app.load('history', { base, quotes: codes, from: start, to: end })
    } else {
      setShow(false)
      app.clear('history')
      void app.load('currency', { base, quotes: codes })
    }
  }
  return (
    <section id="currency">
      <h2>
        <Icon name="currency" />
        Currency <Badge state={currency} />
      </h2>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit(false)
        }}
      >
        <label className="short">
          Base
          <input
            required
            list="codes"
            maxLength={3}
            value={base}
            onChange={(e) => setBase(e.target.value.toUpperCase())}
          />
        </label>
        <datalist id="codes">
          {['INR', 'USD', 'EUR', 'GBP', 'JPY', 'CAD', 'AUD', 'CHF'].map((c) => (
            <option key={c}>{c}</option>
          ))}
        </datalist>
        <label>
          Quotes
          <input
            required
            maxLength={100}
            value={quotes}
            onChange={(e) => setQuotes(e.target.value.toUpperCase())}
          />
        </label>
        <button>Get rates</button>
      </form>
      {error && <p role="alert">{error}</p>}
      <Panel state={currency} empty="No reference rates available.">
        {(rates) => (
          <>
            <h3>
              Reference rates <small>Per 1 {rates[0]?.base}</small>
            </h3>
            {rates.map((r) => (
              <div className="rate" key={r.quote}>
                <b>{r.quote}</b>
                <small>Effective {r.effective_date}</small>
                <strong>{r.rate}</strong>
              </div>
            ))}
          </>
        )}
      </Panel>
      <h3>Rate history {show && <Badge state={history} />}</h3>
      <form
        className="dates"
        onSubmit={(e) => {
          e.preventDefault()
          submit(true)
        }}
      >
        <label>
          From
          <input
            type="date"
            required
            max={end}
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
        </label>
        <label>
          To
          <input
            type="date"
            required
            max={iso(0)}
            min={start}
            value={end}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
        <button>Plot rates</button>
      </form>
      {show ? (
        <Panel state={history} empty="No observations for this interval.">
          {(rows) =>
            [...new Set(rows.map((r) => r.quote))].map((q) => (
              <Chart key={q} rows={rows.filter((r) => r.quote === q)} />
            ))
          }
        </Panel>
      ) : (
        <p>Plot daily observations for the selected pairs. Missing days remain blank.</p>
      )}
    </section>
  )
}
