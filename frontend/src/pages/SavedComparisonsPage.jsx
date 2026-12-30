import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ExternalLink, Pencil, Trash2 } from 'lucide-react'
import { api, apiPaths, errorMessage } from '../lib/api'
import { formatDateTime } from '../lib/format'
import { EmptyState, Notice, PageHeader, Spinner } from '../components/ui'

export default function SavedComparisonsPage() {
  const navigate = useNavigate()
  const [data, setData] = useState({ items: [], total: 0, page: 1, pages: 0 })
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [editingId, setEditingId] = useState(null)
  const [draftName, setDraftName] = useState('')
  const [draftNotes, setDraftNotes] = useState('')
  const [busyId, setBusyId] = useState(null)

  const load = useCallback(async (targetPage) => {
    setLoading(true)
    setError('')
    try {
      const response = await api.get(apiPaths.comparisons, { params: { page: targetPage, page_size: 10 } })
      setData(response.data)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load(page)
  }, [page, load])

  const startEdit = (item) => {
    setEditingId(item.id)
    setDraftName(item.name)
    setDraftNotes(item.notes || '')
    setError('')
  }

  const saveEdit = async (id) => {
    if (!draftName.trim()) {
      setError('A comparison needs a name.')
      return
    }
    setBusyId(id)
    try {
      await api.patch(apiPaths.comparison(id), { name: draftName.trim(), notes: draftNotes.trim() || null })
      setEditingId(null)
      await load(page)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  const remove = async (item) => {
    if (!window.confirm(`Delete the saved comparison “${item.name}”? This cannot be undone.`)) return
    setBusyId(item.id)
    try {
      await api.delete(apiPaths.comparison(item.id))
      if (data.items.length === 1 && page > 1) setPage(page - 1)
      else await load(page)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div>
      <PageHeader
        title="Saved comparisons"
        lead="Your shortlisted fund sets, recomputed live whenever you reopen them. Rename or remove them at any time."
      >
        <Link to="/compare" className="btn btn-primary">
          New comparison
        </Link>
      </PageHeader>

      {error ? (
        <div className="mb-4">
          <Notice tone="error">{error}</Notice>
        </div>
      ) : null}

      {loading && data.items.length === 0 ? <Spinner label="Loading saved comparisons" /> : null}

      {!loading && !error && data.items.length === 0 ? (
        <EmptyState
          title="Nothing saved yet"
          action={
            <Link to="/compare" className="btn btn-primary">
              Compare funds and save the set
            </Link>
          }
        >
          When you compare two or more funds, give the comparison a name and it will appear here for quick access.
        </EmptyState>
      ) : null}

      {data.items.length > 0 ? (
        <ul className="space-y-4 list-none m-0 p-0">
          {data.items.map((item) => (
            <li key={item.id} className="panel p-5">
              {editingId === item.id ? (
                <div className="space-y-3">
                  <div>
                    <label className="label" htmlFor={`name-${item.id}`}>
                      Name
                    </label>
                    <input
                      id={`name-${item.id}`}
                      className="field"
                      maxLength={120}
                      value={draftName}
                      onChange={(event) => setDraftName(event.target.value)}
                    />
                  </div>
                  <div>
                    <label className="label" htmlFor={`notes-${item.id}`}>
                      Notes
                    </label>
                    <textarea
                      id={`notes-${item.id}`}
                      className="field"
                      rows={2}
                      maxLength={1000}
                      value={draftNotes}
                      onChange={(event) => setDraftNotes(event.target.value)}
                    />
                  </div>
                  <div className="flex gap-2">
                    <button type="button" className="btn btn-primary" disabled={busyId === item.id} onClick={() => saveEdit(item.id)}>
                      {busyId === item.id ? 'Saving…' : 'Save changes'}
                    </button>
                    <button type="button" className="btn btn-secondary" onClick={() => setEditingId(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
                  <div className="min-w-0">
                    <h2 className="text-lg">{item.name}</h2>
                    {item.notes ? <p className="mt-1 text-sm text-muted">{item.notes}</p> : null}
                    <p className="mt-2 text-sm text-ink-soft">
                      {(item.funds || []).map((fund, index) => (
                        <span key={fund.id}>
                          {index > 0 ? ' · ' : ''}
                          <Link to={`/funds/${fund.id}`} className="link">
                            {fund.scheme_name}
                          </Link>
                        </span>
                      ))}
                    </p>
                    <p className="num mt-2 text-xs text-muted">Updated {formatDateTime(item.updated_at)}</p>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => navigate(`/compare?ids=${(item.fund_ids || []).join(',')}`)}
                    >
                      <ExternalLink size={14} aria-hidden="true" /> Open comparison
                    </button>
                    <button type="button" className="btn btn-secondary" onClick={() => startEdit(item)}>
                      <Pencil size={14} aria-hidden="true" /> Rename
                    </button>
                    <button type="button" className="btn btn-danger" disabled={busyId === item.id} onClick={() => remove(item)}>
                      <Trash2 size={14} aria-hidden="true" /> Delete
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : null}

      {data.pages > 1 ? (
        <nav className="mt-5 flex items-center justify-between" aria-label="Pagination">
          <button type="button" className="btn btn-secondary" disabled={page <= 1 || loading} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <span className="num text-sm text-muted">
            Page {page} of {data.pages}
          </span>
          <button type="button" className="btn btn-secondary" disabled={page >= data.pages || loading} onClick={() => setPage(page + 1)}>
            Next
          </button>
        </nav>
      ) : null}
    </div>
  )
}
