import { createRoot } from 'react-dom/client'
import { useState } from 'react'
import { useDashboard, type Dashboard } from './store'
import { Badge, clock, Icon, Link, Panel } from './common'
import { Weather } from './Weather'
import { Currency } from './Currency'
import './style.css'

function Research({ app }: { app: Dashboard }) {
  const [topic, setTopic] = useState('machine learning')
  const state = app.store.research
  return (
    <section id="research">
      <h2>
        <Icon name="research" />
        Research <Badge state={state} />
      </h2>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void app.load('research', { q: topic.trim() })
        }}
      >
        <label>
          Topic
          <input
            required
            pattern=".*\S.*"
            maxLength={120}
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
          />
        </label>
        <button>Search papers</button>
      </form>
      <p>OpenAlex · Crossref fallback</p>
      <Panel state={state} empty="No papers found for this topic.">
        {(items) =>
          items.map((item, i) => (
            <article key={i}>
              <h4>{item.title}</h4>
              <p>
                {item.authors.join(', ') || 'Authors unavailable'} ·{' '}
                {item.publication_date ?? item.publication_year ?? 'Undated'}
              </p>
              <div className="links">
                {item.doi && (
                  <Link
                    href={
                      'https://doi.org/' + item.doi.split('/').map(encodeURIComponent).join('/')
                    }
                  >
                    DOI {item.doi}
                  </Link>
                )}
                {item.links
                  .filter((l) => !item.doi || !l.startsWith('https://doi.org/'))
                  .map((l) => (
                    <Link href={l} key={l}>
                      Source
                    </Link>
                  ))}
              </div>
              <div className="links">
                {item.citations.map((c) => (
                  <span key={c.provider}>
                    {c.provider === 'openalex' ? 'OpenAlex' : 'Crossref'} · {c.count} citations
                  </span>
                ))}
                {!item.citations.length && 'Citation counts unavailable'}
              </div>
            </article>
          ))
        }
      </Panel>
    </section>
  )
}
function Github({ app }: { app: Dashboard }) {
  const state = app.store.github
  return (
    <section id="github">
      <h2>
        <Icon name="github" />
        GitHub discovery <Badge state={state} />
      </h2>
      <p>
        Public repositories created in the past 30 days with more than 10 stars. Ranked by total
        stars, highest first.
      </p>
      <button onClick={() => void app.load('github')}>Refresh repositories</button>
      {typeof state === 'object' && state.data?.incomplete_results && (
        <p role="status">GitHub returned incomplete results.</p>
      )}
      <Panel state={state} empty="No eligible repositories found.">
        {(data) =>
          data.repositories.map((repo) => (
            <article key={repo.full_name}>
              <h4>
                <Link href={repo.url} repo={repo.full_name}>
                  {repo.full_name}
                </Link>
              </h4>
              <p>{repo.description}</p>
              <div className="links">
                <span>{repo.language}</span>
                <span>★ {repo.stars} stars</span>
                <span>{repo.forks} forks</span>
              </div>
              <small>
                Created {clock(repo.created_at)}
                {repo.updated_at && ' · Updated ' + clock(repo.updated_at)}
                {repo.pushed_at && ' · Pushed ' + clock(repo.pushed_at)}
              </small>
            </article>
          ))
        }
      </Panel>
    </section>
  )
}
function App() {
  const app = useDashboard()
  return (
    <>
      <header>
        <nav>
          <a className="brand" href="#top">
            <i aria-hidden="true" />
            Insight<span>Grid</span>
          </a>
          <a href="#weather">Weather</a>
          <a href="#currency">Currency</a>
          <a href="#research">Research</a>
          <a href="#github">GitHub</a>
        </nav>
      </header>
      <main id="top">
        <div className="heading">
          <h1>Overview</h1>
          <button onClick={app.refresh}>
            <Icon name="refresh" />
            Refresh all
          </button>
        </div>
        <div className="grid">
          <Weather app={app} />
          <Currency app={app} />
          <Research app={app} />
          <Github app={app} />
        </div>
      </main>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
