import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Bot, Compass, Scale } from 'lucide-react'
import { api, apiPaths, errorMessage } from '../lib/api'
import { formatDate, formatNumber, formatPercent, truncate } from '../lib/format'
import { Notice, PageHeader, Spinner, StatusDot } from '../components/ui'

export default function DashboardPage() {
  const [filters, setFilters] = useState(null)
  const [health, setHealth] = useState(null)
  const [recent, setRecent] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    const load = async () => {
      setLoading(true)
      setError('')
      try {
        const [filtersResponse, healthResponse, recentResponse] = await Promise.all([
          api.get(apiPaths.fundFilters),
          api.get(apiPaths.health).catch(() => null),
          api.get(apiPaths.funds, {
            params: { has_history: true, plan: 'Direct', sort: 'nav_points', page_size: 6, page: 1 },
          }),
        ])
        if (!active) return
        setFilters(filtersResponse.data)
        setHealth(healthResponse?.data || null)
        setRecent(recentResponse.data.items || [])
      } catch (err) {
        if (active) setError(errorMessage(err))
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [])

  const stats = filters?.stats || {}
  const aiReady = Boolean(health?.ai?.configured)

  return (
    <div>
      <PageHeader
        title="Overview"
        lead="The dataset behind FundLens, the shortcuts you will reuse, and the current state of the analytics and AI layers."
      >
        <Link to="/compare" className="btn btn-primary">
          <Scale size={15} aria-hidden="true" /> New comparison
        </Link>
        <Link to="/funds" className="btn btn-secondary">
          <Compass size={15} aria-hidden="true" /> Find a fund
        </Link>
      </PageHeader>

      {error ? (
        <Notice tone="error" title="Could not load the overview">
          {error}
        </Notice>
      ) : null}

      {loading && !filters ? <Spinner label="Loading dataset summary" /> : null}

      {filters ? (
        <>
          <section aria-label="Dataset summary" className="panel grid grid-cols-2 gap-px bg-line md:grid-cols-4 overflow-hidden">
            <Stat label="Schemes tracked" value={formatNumber(stats.total_funds)} hint="Every scheme in the latest AMFI master" />
            <Stat label="With NAV history" value={formatNumber(stats.funds_with_history)} hint="Enough history to compute analytics" />
            <Stat label="NAV observations" value={formatNumber(stats.nav_observations)} hint="Daily NAV rows stored" />
            <Stat label="Latest NAV date" value={stats.latest_nav_date ? formatDate(stats.latest_nav_date) : '—'} hint="Newest published NAV in the database" />
          </section>

          <div className="mt-7 grid gap-7 lg:grid-cols-[1.35fr_0.85fr]">
            <section>
              <div className="flex items-baseline justify-between mb-3">
                <h2 className="text-xl">Funds with the longest NAV history</h2>
                <Link to="/funds?has_history=true&sort=nav_points" className="text-sm link">
                  See all
                </Link>
              </div>
              {recent.length === 0 ? (
                <p className="text-sm text-muted panel p-5">No funds with history yet. Run the ingestion script to populate data.</p>
              ) : (
                <ul className="panel divide-y divide-line list-none m-0 p-0">
                  {recent.map((fund) => (
                    <li key={fund.id}>
                      <Link
                        to={`/funds/${fund.id}`}
                        className="flex items-center justify-between gap-3 px-4 py-3 no-underline text-ink hover:bg-[#eef4f1]"
                      >
                        <span className="min-w-0">
                          <span className="block text-sm font-medium leading-snug">{truncate(fund.scheme_name, 72)}</span>
                          <span className="mt-0.5 block text-xs text-muted">
                            {fund.amc_name || 'AMC not listed'} · {fund.category || 'Category not listed'}
                          </span>
                        </span>
                        <span className="num shrink-0 text-sm font-semibold">
                          {formatNumber(fund.nav_points)}
                          <span className="block text-[0.68rem] font-normal text-muted">NAV points</span>
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}

              <h2 className="text-xl mt-8 mb-3">Browse by category</h2>
              <div className="flex flex-wrap gap-2">
                {(filters.categories || []).slice(0, 14).map((category) => (
                  <Link key={category} to={`/funds?category=${encodeURIComponent(category)}`} className="tag hover:!border-ink no-underline !py-1 !px-2.5">
                    {category}
                  </Link>
                ))}
              </div>
            </section>

            <aside className="space-y-6">
              <section className="panel p-5">
                <h2 className="text-lg flex items-center gap-2">
                  <span className="flex h-7 w-7 items-center justify-center rounded bg-brass-soft text-brass">
                    <Bot size={15} aria-hidden="true" />
                  </span>
                  AI explainer
                </h2>
                <p className="mt-3 flex items-center gap-2 text-sm">
                  <StatusDot tone={aiReady ? 'ok' : 'warn'} />
                  {aiReady ? (
                    <span>
                      Connected via <strong>{health.ai.provider}</strong>
                      {health.ai.model ? ` · ${health.ai.model}` : ''}
                    </span>
                  ) : (
                    <span>Provider key missing on the server</span>
                  )}
                </p>
                <p className="mt-2 text-sm text-muted leading-relaxed">
                  {aiReady
                    ? 'Explanations and chat use the verified metrics you see on this site and cite documents from the knowledge base.'
                    : 'Browsing, charts and comparisons work. To enable plain-language explanations, set a Groq or OpenAI key on the backend and run POST /api/rag/documents/seed.'}
                </p>
                <Link to="/ask" className="mt-3 inline-flex items-center gap-1.5 text-sm link font-semibold">
                  Open the explainer <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </section>

              <section className="panel p-5 text-sm">
                <h2 className="text-lg">Data freshness</h2>
                <dl className="mt-3 space-y-2 text-sm">
                  <div className="flex justify-between gap-3">
                    <dt className="text-muted">Database</dt>
                    <dd className="font-medium">{health?.database?.status === 'ok' ? 'Connected' : health ? 'Degraded' : 'Unknown'}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-muted">Embeddings</dt>
                    <dd className="font-medium">{health?.embeddings?.configured ? health.embeddings.model : 'Not configured'}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-muted">API version</dt>
                    <dd className="num font-medium">{health?.version || '—'}</dd>
                  </div>
                </dl>
              </section>
            </aside>
          </div>
        </>
      ) : null}
    </div>
  )
}

function Stat({ label, value, hint }) {
  return (
    <div className="bg-panel px-4 py-4">
      <p className="text-xs text-muted">{label}</p>
      <p className="num mt-1 font-display text-2xl font-semibold leading-none">{value}</p>
      <p className="mt-2 text-[0.72rem] leading-snug text-muted">{hint}</p>
    </div>
  )
}
