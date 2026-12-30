import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, FileSearch, LineChart, MessageSquareText } from 'lucide-react'
import { api, apiPaths } from '../lib/api'
import { formatDate, formatNumber } from '../lib/format'

const CAPABILITIES = [
  {
    icon: LineChart,
    title: 'Returns you can check',
    body: 'Trailing 1M to 5Y returns, CAGR by window, and distributions of rolling returns — all recomputed from daily NAV history, with the formula version recorded alongside each result.',
  },
  {
    icon: FileSearch,
    title: 'Risk placed beside return',
    body: 'Annualised volatility, Sharpe ratio and maximum drawdown show what the journey looked like. Rows with too little history say so instead of guessing.',
  },
  {
    icon: MessageSquareText,
    title: 'Answers grounded in numbers',
    body: 'The AI explainer reads verified metrics and a curated knowledge base first, cites its sources, and declines to recommend what you should buy or sell.',
  },
]

const STEPS = [
  {
    title: 'Fetch official NAV files',
    body: 'Daily NAV snapshots and five-year histories arrive from AMFI per AMC, with retries and recorded ingestion runs.',
  },
  {
    title: 'Clean and compute',
    body: 'Duplicates, bad dates and stale schemes are filtered out. Validated series feed a single analytics engine for every screen.',
  },
  {
    title: 'Compare and ask',
    body: 'Select two to six funds, save the comparison, then ask for a plain-language reading of the same verified metrics with citations.',
  },
]

export default function LandingPage() {
  const [stats, setStats] = useState(null)

  useEffect(() => {
    let active = true
    api
      .get(apiPaths.fundFilters, { timeout: 10000 })
      .then((response) => {
        if (active) setStats(response.data.stats)
      })
      .catch(() => {
        if (active) setStats(null)
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <div>
      <section className="grid gap-10 lg:grid-cols-[1.25fr_0.9fr] lg:gap-12 lg:items-end pt-2 md:pt-6">
        <div>
          <p className="text-sm font-semibold text-brass">Indian mutual fund research, minus the sales pitch</p>
          <h1 className="mt-3 font-display text-[2.7rem] leading-[1.02] sm:text-[3.4rem] lg:text-[4.15rem] tracking-[-0.035em]">
            See what a fund has actually done.
          </h1>
          <p className="mt-5 max-w-xl text-[1.05rem] leading-relaxed text-ink-soft">
            FundLens turns public AMFI NAV files into clear evidence: how a fund has compounded, how bumpy the ride
            was, and how it stacks up next to the alternatives you are weighing.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link to="/funds" className="btn btn-primary">
              Explore funds <ArrowRight size={16} aria-hidden="true" />
            </Link>
            <Link to="/compare" className="btn btn-secondary">
              Compare side by side
            </Link>
          </div>
        </div>

        <aside className="panel overflow-hidden" aria-label="Current FundLens data snapshot">
          <div className="rule-top px-5 pt-5 pb-4">
            <p className="font-display text-lg font-semibold">Today’s data sheet</p>
            <p className="text-sm text-muted">Read live from the FundLens database.</p>
          </div>
          <div className="tick-rule mx-5" aria-hidden="true" />
          <dl className="grid grid-cols-2 gap-px bg-line px-0">
            <SnapshotCell label="Schemes tracked" value={stats ? formatNumber(stats.total_funds) : '…'} />
            <SnapshotCell label="With NAV history" value={stats ? formatNumber(stats.funds_with_history) : '…'} />
            <SnapshotCell label="NAV observations" value={stats ? formatNumber(stats.nav_observations) : '…'} />
            <SnapshotCell label="Latest NAV date" value={stats?.latest_nav_date ? formatDate(stats.latest_nav_date) : '…'} />
          </dl>
          <p className="px-5 py-3 text-xs leading-relaxed text-muted border-t border-line">
            Source: AMFI NAV files ({stats?.latest_nav_date ? `latest ${formatDate(stats.latest_nav_date)}` : 'latest available'}).
            Calculations are transparent and reproducible; every metric records its methodology version.
          </p>
        </aside>
      </section>

      <section className="mt-16 md:mt-20">
        <h2 className="font-display text-2xl md:text-[1.75rem] max-w-xl">What the numbers can tell you</h2>
        <div className="mt-6 grid gap-8 md:grid-cols-3">
          {CAPABILITIES.map(({ icon: Icon, title, body }) => (
            <article key={title} className="border-t-2 border-ink pt-4">
              <Icon size={20} className="text-brass" aria-hidden="true" />
              <h3 className="mt-3 text-lg">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted">{body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mt-16 md:mt-20 grid gap-8 lg:grid-cols-[0.8fr_1.2fr]">
        <div>
          <h2 className="font-display text-2xl md:text-[1.75rem]">How FundLens works</h2>
          <p className="mt-3 text-sm leading-relaxed text-muted max-w-sm">
            One pipeline feeds every chart, table and answer. When data is thin, the product says so.
          </p>
        </div>
        <ol className="m-0 list-none p-0 space-y-0">
          {STEPS.map((step, index) => (
            <li key={step.title} className="grid grid-cols-[2.2rem_1fr] gap-3 border-b border-line py-4 first:pt-0 last:border-b-0">
              <span className="num font-display text-xl font-semibold text-brass">{index + 1}</span>
              <div>
                <h3 className="text-base font-semibold">{step.title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted">{step.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section className="mt-16 md:mt-20 panel px-6 py-7 md:px-8 md:py-8 flex flex-col gap-5 md:flex-row md:items-center md:justify-between">
        <div className="max-w-xl">
          <h2 className="font-display text-2xl">Start with a fund you already hold.</h2>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            Search by scheme name or AMC, read its risk and return record, then test it against the alternatives. Sign
            in only when you want to save comparisons or keep a conversation.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Link to="/funds" className="btn btn-primary">
            Open the explorer
          </Link>
          <Link to="/ask" className="btn btn-secondary">
            Ask the explainer
          </Link>
        </div>
      </section>
    </div>
  )
}

function SnapshotCell({ label, value }) {
  return (
    <div className="bg-panel px-5 py-4">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="num mt-1 font-display text-[1.55rem] font-semibold leading-none">{value}</dd>
    </div>
  )
}
