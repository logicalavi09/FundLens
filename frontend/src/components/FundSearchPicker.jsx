import { useEffect, useRef, useState } from 'react'
import { Search, X } from 'lucide-react'
import { api, apiPaths, errorMessage } from '../lib/api'

export default function FundSearchPicker({ selected, onChange, max = 4, placeholder = 'Search funds by name, AMC or scheme code' }) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  const containerRef = useRef(null)

  useEffect(() => {
    const handler = (event) => {
      if (containerRef.current && !containerRef.current.contains(event.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', handler)
    return () => document.removeEventListener('pointerdown', handler)
  }, [])

  useEffect(() => {
    const term = query.trim()
    if (term.length < 2) {
      setResults([])
      setError('')
      return undefined
    }
    let active = true
    const timer = setTimeout(async () => {
      setLoading(true)
      setError('')
      try {
        const response = await api.get(apiPaths.funds, { params: { search: term, page_size: 8, sort: 'nav_points' } })
        if (!active) return
        const chosen = new Set(selected.map((fund) => fund.id))
        setResults((response.data.items || []).filter((fund) => !chosen.has(fund.id)))
      } catch (err) {
        if (active) setError(errorMessage(err))
      } finally {
        if (active) setLoading(false)
      }
    }, 250)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [query, selected])

  const addFund = (fund) => {
    if (selected.length >= max) return
    onChange([...selected, fund])
    setQuery('')
    setResults([])
    setOpen(false)
  }

  const removeFund = (id) => onChange(selected.filter((fund) => fund.id !== id))

  return (
    <div className="relative" ref={containerRef}>
      <label className="label" htmlFor="fund-picker-input">
        Add funds to compare ({selected.length}/{max})
      </label>
      <div className="flex flex-wrap gap-2 mb-2">
        {selected.map((fund) => (
          <span key={fund.id} className="tag !rounded-[4px] !py-1 !pl-2 !pr-1 max-w-full">
            <span className="truncate max-w-[260px]">{fund.scheme_name}</span>
            <button
              type="button"
              onClick={() => removeFund(fund.id)}
              className="rounded p-0.5 hover:bg-line cursor-pointer bg-transparent border-0 text-ink-soft"
              aria-label={`Remove ${fund.scheme_name}`}
            >
              <X size={13} aria-hidden="true" />
            </button>
          </span>
        ))}
      </div>
      <div className="relative">
        <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden="true" />
        <input
          id="fund-picker-input"
          className="field !pl-9"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          placeholder={selected.length >= max ? 'Maximum funds selected' : placeholder}
          disabled={selected.length >= max}
          autoComplete="off"
        />
      </div>
      {open && query.trim().length >= 2 && selected.length < max ? (
        <div className="absolute z-20 mt-1 w-full panel max-h-80 overflow-y-auto shadow-md" role="listbox" aria-label="Fund search results">
          {loading ? <p className="px-3 py-3 text-sm text-muted">Searching…</p> : null}
          {error ? <p className="px-3 py-3 text-sm text-down">{error}</p> : null}
          {!loading && !error && results.length === 0 ? (
            <p className="px-3 py-3 text-sm text-muted">No funds match “{query.trim()}”. Try the AMC or scheme name.</p>
          ) : null}
          {results.map((fund) => (
            <button
              key={fund.id}
              type="button"
              role="option"
              aria-selected="false"
              onClick={() => addFund(fund)}
              className="block w-full border-b border-line last:border-b-0 px-3 py-2.5 text-left hover:bg-[#eef4f1] cursor-pointer bg-transparent"
            >
              <span className="block text-sm font-medium leading-snug">{fund.scheme_name}</span>
              <span className="mt-0.5 block text-xs text-muted">
                {fund.amc_name || 'AMC not listed'} · {fund.category || 'Category not listed'} ·{' '}
                {fund.nav_points > 0 ? `${fund.nav_points} NAV points` : 'No NAV history yet'}
              </span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}
