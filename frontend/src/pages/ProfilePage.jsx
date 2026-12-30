import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { api, apiPaths, errorMessage } from '../lib/api'
import { formatDate } from '../lib/format'
import { Notice, PageHeader, Spinner } from '../components/ui'

export default function ProfilePage() {
  const { user, signOut, isConfigured } = useAuth()
  const navigate = useNavigate()
  const [profile, setProfile] = useState(null)
  const [displayName, setDisplayName] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    let active = true
    api
      .get(apiPaths.me)
      .then((response) => {
        if (!active) return
        setProfile(response.data)
        setDisplayName(response.data.display_name || '')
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
  }, [])

  const handleSave = async (event) => {
    event.preventDefault()
    setError('')
    setNotice('')
    if (!displayName.trim()) {
      setError('Display name cannot be blank.')
      return
    }
    setSaving(true)
    try {
      const response = await api.patch(apiPaths.me, { display_name: displayName.trim() })
      setProfile(response.data)
      setDisplayName(response.data.display_name || '')
      setNotice('Profile updated.')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async () => {
    const confirmed = window.confirm(
      'Delete your FundLens profile, saved comparisons and chat history? Your Supabase sign-in itself stays active and a fresh empty profile is created if you sign in again.',
    )
    if (!confirmed) return
    setDeleting(true)
    setError('')
    try {
      await api.delete(apiPaths.me)
      await signOut()
      navigate('/', { replace: true })
    } catch (err) {
      setError(errorMessage(err))
      setDeleting(false)
    }
  }

  return (
    <div className="max-w-2xl">
      <PageHeader title="Profile" lead="Your display name and the data FundLens stores about your account." />

      {error ? (
        <div className="mb-4">
          <Notice tone="error">{error}</Notice>
        </div>
      ) : null}
      {notice ? (
        <div className="mb-4">
          <Notice tone="info">{notice}</Notice>
        </div>
      ) : null}

      {loading ? <Spinner label="Loading profile" /> : null}

      {!loading && profile ? (
        <>
          <form onSubmit={handleSave} className="panel p-5 space-y-4">
            <div>
              <p className="text-xs text-muted">Email</p>
              <p className="font-medium">{profile.email || user?.email || 'Not provided'}</p>
            </div>
            <div>
              <label className="label" htmlFor="profile-name">
                Display name
              </label>
              <input
                id="profile-name"
                className="field"
                maxLength={80}
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
              />
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button type="submit" className="btn btn-primary" disabled={saving}>
                {saving ? 'Saving…' : 'Save changes'}
              </button>
              <span className="num text-xs text-muted">Member since {formatDate(profile.created_at)}</span>
            </div>
          </form>

          <section className="mt-5 panel p-5 text-sm">
            <h2 className="text-lg">What FundLens stores</h2>
            <ul className="mt-2 list-disc pl-5 space-y-1 text-muted">
              <li>Your display name and email, copied from your Supabase account when you first sign in.</li>
              <li>Comparisons you explicitly save.</li>
              <li>Conversations you start in the AI explainer, including citations shown with each answer.</li>
            </ul>
            <p className="mt-2 text-muted">
              Authentication is handled by Supabase. FundLens never sees your password and does not store PAN, bank
              details or portfolio holdings.
            </p>
          </section>

          <section className="mt-5 panel p-5 border-[#e0b6ae]">
            <h2 className="text-lg text-down">Delete app data</h2>
            <p className="mt-1 text-sm text-muted">
              Removes your FundLens profile, saved comparisons and chat history. This cannot be undone.
            </p>
            <button type="button" className="btn btn-danger mt-3" onClick={handleDelete} disabled={deleting}>
              {deleting ? 'Deleting…' : 'Delete my FundLens data'}
            </button>
            {!isConfigured ? (
              <p className="mt-2 text-xs text-muted">Running with the local development token; deletion clears server-side data for that token.</p>
            ) : null}
          </section>
        </>
      ) : null}
    </div>
  )
}
