import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Search, SlidersHorizontal, X } from 'lucide-react'
import { api, apiPaths, errorMessage } from '../lib/api'
import { formatDate, formatNav, formatNumber, truncate } from '../lib/format'
import { EmptyState, Notice, PageHeader } from '../components/ui'

const PAGE_SIZE = 15

function SelectField({ id, label, value, onChange, options, allLabel }) {
  return (
    <div>
      <label htmlFor={id} className="label">
        {label}
      </label>
      <select id={id} className="field !py-2" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{allLabel}</option>
        {options.map((option) => {
          const item = typeof option === 'string' ? { value: option, label: option } : option
          return (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          )
        })}
      </select>
    </div>
  )
}

export default function FundExplorerPage() {
  const [params, setParams] = useSearchParams()
  const [filters, setFilters] = useState({ categories: [], amcs: [], plans: [], stats: {} })
  const [data, setData] = useState({ items: [], total: 0, page: 1, pages: 0 })
  const [searchInput, setSearchInput] = useState(params.get('q') || '')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [showFilters, setShowFilters] = useState(false)

  const query = useMemo(
    () => ({
      q: params.get('q') || '',
      category: params.get('category') || '',
      amc: params.get('amc') || '',
      plan: params.get('plan') || '',
      has_history: params.get('has_history') || '',
      sort: params.get('sort') || 'name',
      page: Math.max(1, Number(params.get('page') || 1)),
    }),
    [params],
  )

  useEffect(() => {
    let active = true
    api
      .get(apiPaths.fundFilters)
      .then((response) => {
        if (active) setFilters(response.data)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    setSearchInput(query.q)
  }, [query.q])

  useEffect(() => {
    const timer = setTimeout(() => {
      if (searchInput.trim() !== query.q) {
        updateParams({ q: searchInput.trim(), page: '' })
      }
    }, 320)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchInput])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    const request = {
      page: query.page,
      page_size: PAGE_SIZE,
      sort: query.sort,
    }
    if (query.q) request.search = query.q
    if (query.category) request.category = query.category
    if (query.amc) request.amc = query.amc
    if (query.plan) request.plan = query.plan
    if (query.has_history) request.has_history = query.has_history
    api
      .get(apiPaths.funds, { params: request })
      .then((response) => {
        if (!active) return
        setData(response.data)
        if (response.data.pages > 0 && query.page > response.data.pages) {
          updateParams({ page: '' })
        }
      })
      .catch((err) => {
        if (active) setError(errorMessage(err))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query.q, query.category, query.amc, query.plan, query.has_history, query.sort, query.page])

  function updateParams(updates) {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(updates)) {
      if (value === '' || value === null || value === undefined) next.delete(key)
      else next.set(key, String(value))
    }
    if (!('page' in updates)) next.delete('page')
    setParams(next, { replace: true })
  }

  const activeFilterCount = ['category', 'amc', 'plan', 'has_history'].filter((key) => query[key]).length

  return (
    <div>
      <PageHeader
        title="Fund explorer"
        lead="Search every scheme in the latest AMFI master. Funds with NAV history show their computed analytics; the rest are still browsable."
      />

      <div className="panel p-4 md:p-5">
        <div className="flex flex-col gap-3 md:flex-row md:items-center">
          <div className="relative flex-1">
            <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden="true" />
            <label htmlFor="fund-search" className="sr-only">
              Search funds
            </label>
            <input
              id="fund-search"
              className="field !pl-9"
              placeholder="Search by scheme name, AMC or category"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
            />
            {searchInput ? (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setSearchInput('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted hover:text-ink bg-transparent border-0 cursor-pointer"
              >
                <X size={15} aria-hidden="true" />
              </button>
            ) : null}
          </div>
          <div className="flex items-center gap-2">
            <select
              aria-label="Sort funds"
              className="field !py-2 !w-auto"
              value={query.sort}
              onChange={(event) => updateParams({ sort: event.target.value === 'name' ? '' : event.target.value })}
            >
              <option value="name">Sort: Name A–Z</option>
              <option value="name_desc">Sort: Name Z–A</option>
              <option value="nav_points">Sort: Longest history</option>
              <option value="latest_nav_date">Sort: Newest NAV</option>
            </select>
            <button
              type="button"
              className="btn btn-secondary md:hidden"
              onClick={() => setShowFilters((open) => !open)}
              aria-expanded={showFilters}
            >
              <SlidersHorizontal size={15} aria-hidden="true" /> Filters{activeFilterCount ? ` (${activeFilterCount})` : ''}
            </button>
          </div>
        </div>

        <div className={`${showFilters ? 'grid' : 'hidden'} md:grid mt-4 grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4`}>
          <SelectField
            id="filter-category"
            label="Category"
            value={query.category}
            onChange={(value) => updateParams({ category: value })}
            options={filters.categories || []}
            allLabel="All categories"
          />
          <SelectField
            id="filter-amc"
            label="AMC"
            value={query.amc}
            onChange={(value) => updateParams({ amc: value })}
            options={filters.amcs || []}
            allLabel="All AMCs"
          />
          <SelectField
            id="filter-plan"
            label="Plan"
            value={query.plan}
            onChange={(value) => updateParams({ plan: value })}
            options={filters.plans?.length ? filters.plans : ['Direct', 'Regular']}
            allLabel="Direct and Regular"
          />
          <SelectField
            id="filter-history"
            label="NAV history"
            value={query.has_history}
            onChange={(value) => updateParams({ has_history: value })}
            options={[
              { value: 'true', label: 'Has NAV history' },
              { value: 'false', label: 'No NAV history yet' },
            ]}
            allLabel="Any"
          />
        </div>

        {activeFilterCount > 0 ? (
          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-muted">Active filters:</span>
            {query.category ? <FilterChip label={query.category} onRemove={() => updateParams({ category: '' })} /> : null}
            {query.amc ? <FilterChip label={query.amc} onRemove={() => updateParams({ amc: '' })} /> : null}
            {query.plan ? <FilterChip label={`${query.plan} plan`} onRemove={() => updateParams({ plan: '' })} /> : null}
            {query.has_history ? (
              <FilterChip
                label={query.has_history === 'true' ? 'Has NAV history' : 'No NAV history'}
                onRemove={() => updateParams({ has_history: '' })}
              />
            ) : null}
            <button
              type="button"
              className="text-xs link bg-transparent border-0 cursor-pointer"
              onClick={() => updateParams({ category: '', amc: '', plan: '', has_history: '' })}
            >
              Clear all
            </button>
          </div>
        ) : null}
      </div>

      {error ? (
        <div className="mt-5">
          <Notice tone="error" title="Could not load funds">
            {error}
          </Notice>
        </div>
      ) : null}

      <div className="mt-5 flex items-center justify-between gap-3 text-sm text-muted">
        <span aria-live="polite">
          {loading ? 'Loading…' : `${formatNumber(data.total)} scheme${data.total === 1 ? '' : 's'} found`}
          {data.pages > 0 && !loading ? ` · page ${data.page} of ${data.pages}` : ''}
        </span>
      </div>

      {!loading && !error && data.items.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            title="No schemes match those filters"
            action={
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setSearchInput('')
                  setParams(new URLSearchParams(), { replace: true })
                }}
              >
                Reset search and filters
              </button>
            }
          >
            Try a shorter search term, or clear the filters to browse the full AMFI list.
          </EmptyState>
        </div>
      ) : null}

      {data.items.length > 0 ? (
        <div className="panel mt-3 overflow-x-auto">
          <table className="data-table min-w-[780px]">
            <thead>
              <tr>
                <th scope="col">Scheme</th>
                <th scope="col">Plan</th>
                <th scope="col" className="text-right">Latest NAV</th>
                <th scope="col">NAV date</th>
                <th scope="col" className="text-right">History</th>
                <th scope="col"><span className="sr-only">Open</span></th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((fund) => (
                <tr key={fund.id}>
                  <td className="max-w-[380px]">
                    <Link to={`/funds/${fund.id}`} className="font-medium text-ink no-underline hover:underline">
                      {truncate(fund.scheme_name, 88)}
                    </Link>
                    <span className="mt-0.5 block text-xs text-muted">
                      {fund.amc_name || 'AMC not listed'} · {fund.category || 'Category not listed'} · #{fund.scheme_code}
                    </span>
                  </td>
                  <td className="whitespace-nowrap text-xs">
                    <span className="block">{fund.plan || '—'}</span>
                    <span className="text-muted">{fund.option || '—'}</span>
                  </td>
                  <td className="num text-right whitespace-nowrap">{formatNav(fund.latest_nav)}</td>
                  <td className="whitespace-nowrap text-sm">{formatDate(fund.latest_nav_date)}</td>
                  <td className="num text-right whitespace-nowrap">
                    {fund.nav_points > 0 ? (
                      <span>
                        {formatNumber(fund.nav_points)}
                        <span className="block text-[0.68rem] text-muted">points</span>
                      </span>
                    ) : (
                      <span className="text-xs text-muted">None yet</span>
                    )}
                  </td>
                  <td className="text-right">
                    <Link to={`/funds/${fund.id}`} className="text-sm link whitespace-nowrap">
                      View
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {data.pages > 1 ? (
        <nav className="mt-4 flex items-center justify-between gap-3" aria-label="Pagination">
          <button
            type="button"
            className="btn btn-secondary"
            disabled={query.page <= 1 || loading}
            onClick={() => updateParams({ page: query.page - 1 })}
          >
            Previous
          </button>
          <span className="num text-sm text-muted">
            Page {query.page} of {data.pages}
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={query.page >= data.pages || loading}
            onClick={() => updateParams({ page: query.page + 1 })}
          >
            Next
          </button>
        </nav>
      ) : null}
    </div>
  )
}

function FilterChip({ label, onRemove }) {
  return (
    <span className="tag !py-1 !pl-2.5 !pr-1">
      {label}
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove filter ${label}`}
        className="rounded p-0.5 hover:bg-line cursor-pointer bg-transparent border-0 text-ink-soft"
      >
        <X size={12} aria-hidden="true" />
      </button>
    </span>
  )
}
