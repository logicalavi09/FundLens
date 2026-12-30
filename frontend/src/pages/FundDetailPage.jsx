import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Bot, Plus, RefreshCw } from 'lucide-react'
import { api, apiPaths, errorMessage } from '../lib/api'
import { formatDate, formatNav, formatNumber, formatPercent, formatRatio, TONE_CLASS, toneFor } from '../lib/format'
import { NavChart } from '../components/charts.jsx'
import { Notice, PageHeader, Spinner } from '../components/ui'

const RANGES = [
  { key: '1Y', years: 1 },
  { key: '3Y', years: 3 },
  { key: '5Y', years: 5 },
  { key: 'All', years: null },
]

const WINDOW_COLUMNS = [
  { key: '1Y', label: '1 year' },
  { key: '3Y', label: '3 years' },
  { key: '5Y', label: '5 years' },
  { key: 'since_inception', label: 'Since history start' },
]

const WINDOW_ROWS = [
  { key: 'cagr', label: 'CAGR', hint: 'Compound annual growth rate over the window.', kind: 'percent', signed: true },
  { key: 'volatility', label: 'Volatility', hint: 'Annualised standard deviation of daily returns.', kind: 'percent' },
  { key: 'sharpe', label: 'Sharpe ratio', hint: 'Annualised excess return per unit of volatility.', kind: 'ratio' },
  { key: 'max_drawdown', label: 'Max drawdown', hint: 'Largest peak-to-trough decline in the window.', kind: 'percent', signed: true },
]

const PERIOD_ORDER = ['1M', '3M', '6M', '1Y', '3Y', '5Y']
const PERIOD_LABELS = { '1M': '1 month', '3M': '3 months', '6M': '6 months', '1Y': '1 year', '3Y': '3 years', '5Y': '5 years' }

function metricCell(metric, kind) {
  if (!metric || metric.status !== 'ok' || metric.value === null || metric.value === undefined) {
    return { text: '—', title: metric?.reason || 'Insufficient history', tone: 'neutral', ok: false }
  }
  const text = kind === 'ratio' ? formatRatio(metric.value) : formatPercent(metric.value, { digits: 2, signed: true })
  const tone = kind === 'percent' ? toneFor(metric.value) : 'neutral'
  return { text, title: '', tone, ok: true }
}

export default function FundDetailPage() {
  const { fundId } = useParams()
  const navigate = useNavigate()
  const [fund, setFund] = useState(null)
  const [metricsResponse, setMetricsResponse] = useState(null)
  const [nav, setNav] = useState(null)
  const [range, setRange] = useState('3Y')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notFound, setNotFound] = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    setNotFound(false)
    Promise.all([
      api.get(apiPaths.fund(fundId)),
      api.get(apiPaths.fundMetrics(fundId)),
      api.get(apiPaths.fundNav(fundId), { params: { max_points: 10000 } }),
    ])
      .then(([fundResponse, metricsRes, navResponse]) => {
        if (!active) return
        setFund(fundResponse.data)
        setMetricsResponse(metricsRes.data)
        setNav(navResponse.data)
      })
      .catch((err) => {
        if (!active) return
        const apiError = err?.response?.data?.error
        if (err?.response?.status === 404 || apiError?.code === 'not_found') setNotFound(true)
        else setError(errorMessage(err))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [fundId])

  const refreshMetrics = async () => {
    setRefreshing(true)
    try {
      const response = await api.get(apiPaths.fundMetrics(fundId), { params: { refresh: true } })
      setMetricsResponse(response.data)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setRefreshing(false)
    }
  }

  const chartItems = useMemo(() => {
    const items = nav?.items || []
    if (!items.length) return []
    const rangeDef = RANGES.find((item) => item.key === range)
    if (!rangeDef?.years) return items
    const lastDate = new Date(`${items[items.length - 1].date}T00:00:00`)
    const cutoff = new Date(lastDate)
    cutoff.setFullYear(cutoff.getFullYear() - rangeDef.years)
    return items.filter((point) => new Date(`${point.date}T00:00:00`) >= cutoff)
  }, [nav, range])

  const payload = metricsResponse?.metrics

  if (loading) return <Spinner label="Loading fund" />

  if (notFound) {
    return (
      <div>
        <PageHeader title="Fund not found" lead="That fund id is not in the FundLens database." />
        <Link to="/funds" className="btn btn-primary">
          <ArrowLeft size={15} aria-hidden="true" /> Back to the explorer
        </Link>
      </div>
    )
  }

  if (error && !fund) {
    return (
      <Notice tone="error" title="Could not load this fund">
        {error}
      </Notice>
    )
  }

  if (!fund) return null
  const insufficient = payload?.status === 'insufficient_data'

  return (
    <div>
      <Link to="/funds" className="inline-flex items-center gap-1.5 text-sm link mb-4">
        <ArrowLeft size={14} aria-hidden="true" /> All funds
      </Link>

      <header className="border-b border-line pb-6">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
          <div className="max-w-3xl">
            <h1 className="text-[1.75rem] md:text-[2.15rem] leading-tight">{fund.scheme_name}</h1>
            <div className="mt-3 flex flex-wrap gap-2">
              {fund.amc_name ? <span className="tag">{fund.amc_name}</span> : null}
              {fund.category ? <span className="tag">{fund.category}</span> : null}
              {fund.plan ? <span className="tag">{fund.plan} plan</span> : null}
              {fund.option ? <span className="tag">{fund.option}</span> : null}
              <span className="tag num">Scheme code {fund.scheme_code}</span>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-primary" onClick={() => navigate(`/compare?add=${fund.id}`)}>
              <Plus size={15} aria-hidden="true" /> Add to compare
            </button>
            <Link to={`/ask?fund=${fund.id}`} className="btn btn-secondary">
              <Bot size={15} aria-hidden="true" /> Ask AI about this fund
            </Link>
          </div>
        </div>

        <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
          <div>
            <dt className="text-xs text-muted">Latest NAV</dt>
            <dd className="num mt-0.5 font-display text-xl font-semibold">{formatNav(fund.latest_nav)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">NAV date</dt>
            <dd className="num mt-0.5 text-[0.95rem] font-medium">{formatDate(fund.latest_nav_date)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">NAV observations</dt>
            <dd className="num mt-0.5 text-[0.95rem] font-medium">{formatNumber(fund.nav_points)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">History covers</dt>
            <dd className="num mt-0.5 text-[0.95rem] font-medium">
              {fund.history_start_date ? `${formatDate(fund.history_start_date)} – ${formatDate(fund.history_end_date)}` : 'No history yet'}
            </dd>
          </div>
        </dl>
      </header>

      {error ? (
        <div className="mt-5">
          <Notice tone="error">{error}</Notice>
        </div>
      ) : null}

      <section className="mt-7">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <h2 className="text-xl">NAV history</h2>
          {nav && nav.count > 0 ? (
            <div className="flex items-center gap-1 rounded-[4px] border border-line bg-panel p-1" role="group" aria-label="Chart range">
              {RANGES.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setRange(item.key)}
                  aria-pressed={range === item.key}
                  className={`rounded px-2.5 py-1 text-xs font-semibold cursor-pointer border-0 ${
                    range === item.key ? 'bg-ink text-paper' : 'bg-transparent text-ink-soft hover:bg-[#e6eeea]'
                  }`}
                >
                  {item.key}
                </button>
              ))}
            </div>
          ) : null}
        </div>
        <div className="panel p-3 md:p-5">
          {chartItems.length > 0 ? (
            <NavChart items={chartItems} />
          ) : (
            <p className="py-8 text-center text-sm text-muted">No NAV series is stored for this scheme yet.</p>
          )}
        </div>
        {chartItems.length > 0 ? (
          <p className="mt-2 text-xs text-muted">
            Daily NAV per unit from {formatDate(chartItems[0].date)} to {formatDate(chartItems[chartItems.length - 1].date)} ·
            source {fund.data_source || 'AMFI'}
          </p>
        ) : null}
      </section>

      <section className="mt-9">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <h2 className="text-xl">Risk and return by window</h2>
          <div className="flex items-center gap-3 text-xs text-muted">
            {metricsResponse?.computed_at ? (
              <span className="hidden sm:inline">Computed {formatDate(metricsResponse.computed_at)}</span>
            ) : null}
            <button type="button" className="btn btn-secondary !py-1.5 !px-2.5 !text-xs" onClick={refreshMetrics} disabled={refreshing}>
              <RefreshCw size={13} className={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
              {refreshing ? 'Recomputing…' : 'Recompute'}
            </button>
          </div>
        </div>

        {insufficient ? (
          <Notice tone="warn" title="Not enough NAV history for these analytics">
            {payload?.reason || 'At least two NAV observations are needed to compute returns.'} Returns will appear once more
            NAV history has been ingested for this scheme.
          </Notice>
        ) : null}

        <div className="panel mt-3 overflow-x-auto">
          <table className="data-table min-w-[620px]">
            <caption className="sr-only">Risk and return metrics by time window</caption>
            <thead>
              <tr>
                <th scope="col" className="min-w-[160px]">Metric</th>
                {WINDOW_COLUMNS.map((column) => {
                  const window = payload?.windows?.[column.key]
                  return (
                    <th key={column.key} scope="col" className="text-right">
                      {column.label}
                      {window?.start_date && window?.end_date ? (
                        <span className="block text-[0.68rem] font-normal text-muted">
                          {formatDate(window.start_date)} – {formatDate(window.end_date)}
                        </span>
                      ) : null}
                    </th>
                  )
                })}
              </tr>
            </thead>
            <tbody>
              {WINDOW_ROWS.map((row) => (
                <tr key={row.key}>
                  <th scope="row" className="text-left font-medium text-ink" title={row.hint}>
                    {row.label}
                  </th>
                  {WINDOW_COLUMNS.map((column) => {
                    const cell = metricCell(payload?.windows?.[column.key]?.[row.key], row.kind)
                    return (
                      <td
                        key={column.key}
                        className={`num text-right ${cell.ok ? TONE_CLASS[cell.tone] : 'text-muted'}`}
                        title={cell.title || undefined}
                      >
                        {cell.text}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-muted">
          A dash means there is not enough history for that window. Weekly or monthly gaps in NAV are handled by the
          analytics engine; values shown are decimal fractions formatted as percentages.
        </p>
      </section>

      {payload?.period_returns ? (
        <section className="mt-9">
          <h2 className="text-xl mb-3">Point-to-point returns</h2>
          <div className="grid grid-cols-2 gap-px bg-line panel overflow-hidden sm:grid-cols-3 lg:grid-cols-6">
            {PERIOD_ORDER.map((label) => {
              const item = payload.period_returns[label]
              const ok = item?.status === 'ok' && item.value !== null && item.value !== undefined
              return (
                <div key={label} className="bg-panel px-4 py-3">
                  <p className="text-xs text-muted">{PERIOD_LABELS[label]}</p>
                  <p
                    className={`num mt-1 font-display text-xl font-semibold ${ok ? TONE_CLASS[toneFor(item.value)] : 'text-muted'}`}
                    title={!ok ? item?.reason || 'Insufficient history' : undefined}
                  >
                    {ok ? formatPercent(item.value, { digits: 2, signed: true }) : '—'}
                  </p>
                </div>
              )
            })}
          </div>
          <p className="mt-2 text-xs text-muted">
            Six-month and shorter periods are cumulative price returns; one-year and longer periods are annualised. NAV
            returns exclude entry loads, exit loads, taxes and fund expenses.
          </p>
        </section>
      ) : null}

      {payload?.rolling_returns ? (
        <section className="mt-9">
          <h2 className="text-xl mb-3">Rolling returns</h2>
          <div className="grid gap-5 lg:grid-cols-2">
            {['1Y', '3Y'].map((label) => (
              <RollingCard key={label} label={label} data={payload.rolling_returns[label]} />
            ))}
          </div>
          <p className="mt-3 text-xs text-muted leading-relaxed">
            Rolling returns start a fresh window on every trading day and annualise the return over the window. They
            show how outcomes depended on when you invested, not just on the final date. Past windows do not predict
            future ones.
          </p>
        </section>
      ) : null}

      <details className="mt-9 panel px-4 py-3 text-sm">
        <summary className="cursor-pointer font-semibold">Methodology and data notes</summary>
        <dl className="mt-3 grid gap-x-8 gap-y-2 sm:grid-cols-2 text-sm">
          <div className="flex justify-between gap-3 border-b border-line pb-2">
            <dt className="text-muted">Methodology version</dt>
            <dd className="num">{payload?.methodology?.version || payload?.schema_version || '—'}</dd>
          </div>
          <div className="flex justify-between gap-3 border-b border-line pb-2">
            <dt className="text-muted">As of date</dt>
            <dd className="num">{formatDate(payload?.as_of_date)}</dd>
          </div>
          <div className="flex justify-between gap-3 border-b border-line pb-2">
            <dt className="text-muted">Data points used</dt>
            <dd className="num">{formatNumber(payload?.data_points)}</dd>
          </div>
          <div className="flex justify-between gap-3 border-b border-line pb-2">
            <dt className="text-muted">Metrics source</dt>
            <dd>{metricsResponse?.cached ? 'Stored (cached) result' : 'Freshly computed'}</dd>
          </div>
        </dl>
        <p className="mt-3 text-xs leading-relaxed text-muted">
          CAGR uses a 365-day year. Volatility is the annualised standard deviation of daily NAV returns; the Sharpe
          ratio subtracts a configured risk-free rate from annualised returns and divides by volatility. Maximum
          drawdown is the largest peak-to-trough fall within the window. All calculations are deterministic and
          reproducible from the stored NAV series.
        </p>
      </details>
    </div>
  )
}

function RollingCard({ label, data }) {
  const ok = data?.status === 'ok'
  return (
    <div className="panel p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-base font-semibold">{label} rolling windows</h3>
        <span className="num text-xs text-muted">{ok ? `${formatNumber(data.observations)} starts` : ''}</span>
      </div>
      {!ok ? (
        <p className="mt-3 text-sm text-muted">{data?.reason || 'Not enough history for rolling returns.'}</p>
      ) : (
        <>
          <dl className="mt-4 grid grid-cols-2 gap-x-5 gap-y-3 sm:grid-cols-3">
            <RollingStat label="Median" value={formatPercent(data.median, { signed: true })} tone={toneFor(data.median)} />
            <RollingStat label="Worst start" value={formatPercent(data.min, { signed: true })} tone={toneFor(data.min)} />
            <RollingStat label="Best start" value={formatPercent(data.max, { signed: true })} tone={toneFor(data.max)} />
            <RollingStat label="Windows positive" value={formatPercent(data.pct_positive, { digits: 1 })} />
            <RollingStat label="Lower quartile" value={formatPercent(data.p25, { signed: true })} tone={toneFor(data.p25)} />
            <RollingStat label="Upper quartile" value={formatPercent(data.p75, { signed: true })} tone={toneFor(data.p75)} />
          </dl>
          <RollingStrip data={data} />
        </>
      )}
    </div>
  )
}

function RollingStat({ label, value, tone = 'neutral' }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`num mt-0.5 text-sm font-semibold ${TONE_CLASS[tone]}`}>{value}</dd>
    </div>
  )
}

function RollingStrip({ data }) {
  const min = data.min
  const max = data.max
  const span = max - min || 1
  const pos = (value) => Math.min(100, Math.max(0, ((value - min) / span) * 100))
  return (
    <div className="mt-5" aria-hidden="true">
      <div className="relative h-7">
        <div className="absolute left-0 right-0 top-1/2 h-[3px] -translate-y-1/2 bg-line" />
        <div
          className="absolute top-1/2 h-[3px] -translate-y-1/2 bg-ink-soft/60"
          style={{ left: `${pos(data.p25)}%`, width: `${Math.max(pos(data.p75) - pos(data.p25), 0)}%` }}
        />
        <div className="absolute top-1/2 h-4 w-[2px] -translate-y-1/2 bg-brass" style={{ left: `${pos(data.median)}%` }} />
      </div>
      <div className="num flex justify-between text-[0.7rem] text-muted">
        <span>Worst {formatPercent(min, { signed: true })}</span>
        <span>Median {formatPercent(data.median, { signed: true })}</span>
        <span>Best {formatPercent(max, { signed: true })}</span>
      </div>
    </div>
  )
}
