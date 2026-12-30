import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Bookmark, Bot, Download, Loader2, Scale } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api, apiPaths, errorMessage } from '../lib/api'
import { comparisonToCsv, downloadText, highlightLeaders } from '../lib/export'
import { formatDate, formatPercent } from '../lib/format'
import CompareTable from '../components/CompareTable.jsx'
import FundSearchPicker from '../components/FundSearchPicker.jsx'
import { NormalizedNavChart } from '../components/charts.jsx'
import { Notice, PageHeader } from '../components/ui'

const MAX_FUNDS = 6

export default function ComparePage() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const { isAuthenticated } = useAuth()
  const [selected, setSelected] = useState([])
  const [comparison, setComparison] = useState(null)
  const [navSeries, setNavSeries] = useState([])
  const [loadingFunds, setLoadingFunds] = useState(false)
  const [comparing, setComparing] = useState(false)
  const [error, setError] = useState('')
  const [saveName, setSaveName] = useState('')
  const [saveNotes, setSaveNotes] = useState('')
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saved, setSaved] = useState(null)
  const idsParam = params.get('ids') || ''
  const addParam = params.get('add') || ''
  const bootstrapped = useRef(false)

  const selectedIds = useMemo(() => selected.map((fund) => fund.id), [selected])
  const idsKey = selectedIds.join(',')

  const replaceIds = useCallback(
    (funds) => {
      const next = new URLSearchParams(params)
      next.delete('add')
      if (funds.length) next.set('ids', funds.map((fund) => fund.id).join(','))
      else next.delete('ids')
      setParams(next, { replace: true })
    },
    [params, setParams],
  )

  // Initial load from the URL (?ids=... and/or ?add=<fundId>)
  useEffect(() => {
    if (bootstrapped.current) return
    bootstrapped.current = true
    const ids = idsParam.split(',').filter(Boolean)
    const wanted = ids.slice(0, MAX_FUNDS)
    const tasks = wanted.map((id) => api.get(apiPaths.fund(id)).then((res) => res.data).catch(() => null))

    const bootstrap = async () => {
      let added = null
      if (addParam) {
        try {
          const response = await api.get(apiPaths.fund(addParam))
          added = response.data
        } catch (err) {
          setError(errorMessage(err))
        }
      }
      setLoadingFunds(true)
      const fetched = (await Promise.all(tasks)).filter(Boolean)
      setLoadingFunds(false)
      const next = [...fetched]
      if (added && !next.some((fund) => fund.id === added.id) && next.length < MAX_FUNDS) next.push(added)
      setSelected(next)
      if (next.length) replaceIds(next)
    }
    bootstrap()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const handleSelectionChange = (funds) => {
    setSelected(funds.slice(0, MAX_FUNDS))
    setSaved(null)
    replaceIds(funds)
  }

  // Run comparison + fetch NAV series whenever the selected funds change
  useEffect(() => {
    if (!idsKey) {
      setComparison(null)
      setNavSeries([])
      return undefined
    }
    const ids = idsKey.split(',')
    if (ids.length < 2) {
      setComparison(null)
      setNavSeries([])
      return undefined
    }
    let active = true
    setComparing(true)
    setError('')
    setSaved(null)
    api
      .post(apiPaths.compare, { fund_ids: ids })
      .then((response) => {
        if (active) setComparison(response.data)
      })
      .catch((err) => {
        if (!active) return
        setComparison(null)
        setError(errorMessage(err))
      })
      .finally(() => {
        if (active) setComparing(false)
      })

    Promise.all(
      ids.map(async (id, index) => {
        const fund = selected.find((item) => item.id === id)
        try {
          const response = await api.get(apiPaths.fundNav(id), { params: { max_points: 320 } })
          return {
            id,
            name: fund?.scheme_name || `Scheme ${index + 1}`,
            points: response.data.items || [],
          }
        } catch {
          return null
        }
      }),
    ).then((series) => {
      if (active) setNavSeries(series.filter(Boolean))
    })

    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idsKey])

  const handleExport = () => {
    if (!comparison) return
    const stamp = new Date().toISOString().slice(0, 10)
    downloadText(`fundlens-comparison-${stamp}.csv`, comparisonToCsv(comparison))
  }

  const handleSave = async (event) => {
    event.preventDefault()
    setSaveError('')
    if (!saveName.trim()) {
      setSaveError('Give this comparison a name so you can find it later.')
      return
    }
    setSaving(true)
    try {
      const response = await api.post(apiPaths.comparisons, {
        name: saveName.trim(),
        notes: saveNotes.trim() || null,
        fund_ids: selectedIds,
      })
      setSaved(response.data)
      setSaveName('')
      setSaveNotes('')
    } catch (err) {
      setSaveError(errorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const leaders = comparison ? highlightLeaders(comparison) : []
  const needsMoreFunds = selected.length < 2

  return (
    <div>
      <PageHeader
        title="Compare funds"
        lead="Put two to six schemes on the same page. Every figure is computed by the same analytics engine, so differences come from the funds, not the screen."
      >
        {comparison ? (
          <>
            <button type="button" className="btn btn-secondary" onClick={handleExport}>
              <Download size={15} aria-hidden="true" /> Export CSV
            </button>
            <Link to={`/ask?funds=${selectedIds.join(',')}`} className="btn btn-primary">
              <Bot size={15} aria-hidden="true" /> Ask AI about these funds
            </Link>
          </>
        ) : null}
      </PageHeader>

      <section className="panel p-4 md:p-5">
        <FundSearchPicker selected={selected} onChange={handleSelectionChange} max={MAX_FUNDS} />
        {loadingFunds ? (
          <p className="mt-2 flex items-center gap-2 text-xs text-muted">
            <Loader2 size={13} className="animate-spin" aria-hidden="true" /> Loading selected funds…
          </p>
        ) : null}
      </section>

      {error ? (
        <div className="mt-5">
          <Notice tone="error" title="Comparison failed">
            {error}
          </Notice>
        </div>
      ) : null}

      {needsMoreFunds ? (
        <div className="mt-6 panel px-6 py-10 text-center">
          <Scale size={26} className="mx-auto text-brass" aria-hidden="true" />
          <h2 className="mt-3 text-xl">
            {selected.length === 1 ? 'Add one more fund to compare' : 'Choose at least two funds'}
          </h2>
          <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-muted">
            Search above by fund name or AMC. Funds with at least roughly a year of NAV history give the fullest
            comparison; funds with shorter history still appear with dashes where data is unavailable.
          </p>
          {!selected.length ? (
            <p className="mt-3 text-sm">
              Not sure where to start?{' '}
              <Link to="/funds?has_history=true&plan=Direct&sort=nav_points" className="link font-semibold">
                Browse funds with NAV history
              </Link>
            </p>
          ) : null}
        </div>
      ) : null}

      {comparing && !comparison ? (
        <div className="mt-6 panel px-6 py-10 text-center text-sm text-muted" role="status">
          <Loader2 size={22} className="mx-auto mb-2 animate-spin text-brass" aria-hidden="true" />
          Computing verified metrics from stored NAV history…
        </div>
      ) : null}

      {comparison ? (
        <div className="mt-8 space-y-9">
          <section>
            <div className="mb-3 flex items-baseline justify-between gap-3">
              <h2 className="text-xl">Growth of ₹100 over the loaded window</h2>
              <span className="text-xs text-muted">Each fund is indexed to 100 at its earliest NAV loaded in this chart</span>
            </div>
            <div className="panel p-3 md:p-4">
              {navSeries.length ? (
                <NormalizedNavChart series={navSeries} />
              ) : (
                <p className="py-8 text-center text-sm text-muted">Fetching NAV history for the chart…</p>
              )}
            </div>
            <p className="mt-2 text-xs text-muted">
              Each line uses the most recent 320 NAV observations available for that fund, so the starting dates can
              differ when history lengths differ. Read it for shape and volatility, not for exact period returns — use
              the table below for those.
            </p>
          </section>

          {leaders.length ? (
            <section>
              <h2 className="text-xl mb-3">Where the numbers differ</h2>
              <div className="panel divide-y divide-line">
                {leaders.map((leader) => (
                  <div key={leader.key} className="grid gap-1 px-4 py-3 sm:grid-cols-[minmax(0,240px)_minmax(0,1fr)] sm:gap-4">
                    <p className="text-sm font-medium text-ink-soft">{leader.label}</p>
                    <p className="text-sm">
                      {leader.funds.map((fund, index) => (
                        <span key={fund.fund_id}>
                          {index > 0 ? ', ' : ''}
                          <Link to={`/funds/${fund.fund_id}`} className="link font-medium">
                            {fund.scheme_name}
                          </Link>
                        </span>
                      ))}
                      <span className="num ml-2 text-xs text-muted">
                        {leader.metric === 'sharpe'
                          ? leader.value.toFixed(2)
                          : formatPercent(leader.value, { signed: leader.metric !== 'volatility' && leader.metric !== 'max_drawdown' ? false : true })}
                      </span>
                    </p>
                  </div>
                ))}
              </div>
              <p className="mt-2 text-xs text-muted">
                These are the highest or lowest historical values in each row among the selected funds. They describe
                the past and are not a recommendation or a prediction. A fund can lead one row and trail another.
              </p>
            </section>
          ) : null}

          <section>
            <h2 className="text-xl mb-3">Full metric comparison</h2>
            <CompareTable comparison={comparison} />
            <p className="mt-2 text-xs text-muted">
              Generated {formatDate(comparison.generated_at)} by {comparison.source}. Hover a metric name for its
              definition. {comparison.disclaimer}
            </p>
          </section>

          <section className="panel p-5">
            <h2 className="text-lg flex items-center gap-2">
              <Bookmark size={17} className="text-brass" aria-hidden="true" /> Save this comparison
            </h2>
            {saved ? (
              <Notice tone="info" title="Comparison saved">
                “{saved.name}” is in your saved list.{' '}
                <Link to="/saved" className="link font-semibold">
                  View saved comparisons
                </Link>
              </Notice>
            ) : isAuthenticated ? (
              <form onSubmit={handleSave} className="mt-3 grid gap-3 md:grid-cols-[1fr_1.4fr_auto_auto] md:items-end">
                {saveError ? (
                  <div className="md:col-span-4">
                    <Notice tone="error">{saveError}</Notice>
                  </div>
                ) : null}
                <div>
                  <label className="label" htmlFor="compare-name">
                    Name
                  </label>
                  <input
                    id="compare-name"
                    className="field"
                    maxLength={120}
                    value={saveName}
                    onChange={(event) => setSaveName(event.target.value)}
                    placeholder="e.g. Large caps I already own"
                  />
                </div>
                <div>
                  <label className="label" htmlFor="compare-notes">
                    Notes (optional)
                  </label>
                  <input
                    id="compare-notes"
                    className="field"
                    maxLength={1000}
                    value={saveNotes}
                    onChange={(event) => setSaveNotes(event.target.value)}
                    placeholder="Why you are comparing these"
                  />
                </div>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? 'Saving…' : 'Save'}
                </button>
              </form>
            ) : (
              <p className="mt-2 text-sm text-muted">
                <Link to="/login" state={{ from: `/compare?ids=${idsKey}` }} className="link font-semibold">
                  Sign in
                </Link>{' '}
                to save this comparison for later. The selection itself lives in the page URL, so you can also bookmark
                it right now.
              </p>
            )}
          </section>
        </div>
      ) : null}
    </div>
  )
}
