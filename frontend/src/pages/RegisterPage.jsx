import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { Notice } from '../components/ui'

export default function RegisterPage() {
  const { signUp, isAuthenticated, loading, isConfigured } = useAuth()
  const navigate = useNavigate()
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [confirmMessage, setConfirmMessage] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (!loading && isAuthenticated && !confirmMessage) return <Navigate to="/dashboard" replace />

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    if (!email.trim() || !password) {
      setError('Enter your email and a password.')
      return
    }
    if (password.length < 8) {
      setError('Use a password with at least 8 characters.')
      return
    }
    setSubmitting(true)
    try {
      const result = await signUp(email.trim(), password, displayName.trim() || undefined)
      if (result.needsEmailConfirmation) {
        setConfirmMessage(
          'Account created. Check your inbox for the confirmation link from Supabase, then sign in.',
        )
      } else {
        navigate('/dashboard', { replace: true })
      }
    } catch (err) {
      setError(err.message || 'Could not create the account.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto max-w-md py-4 md:py-10">
      <h1 className="text-3xl">Create an account</h1>
      <p className="mt-2 text-muted">
        Keep saved comparisons and chat history across devices. FundLens never places orders or asks for PAN or bank
        details.
      </p>

      {!isConfigured ? (
        <div className="mt-5">
          <Notice tone="warn" title="Supabase browser auth is not configured in this build">
            Add <code>VITE_SUPABASE_URL</code> and <code>VITE_SUPABASE_ANON_KEY</code> to{' '}
            <code>frontend/.env</code> to enable registration.
          </Notice>
        </div>
      ) : null}

      {confirmMessage ? (
        <div className="mt-6">
          <Notice tone="info" title="One more step">
            {confirmMessage}{' '}
            <Link to="/login" className="link font-semibold">
              Go to sign in
            </Link>
          </Notice>
        </div>
      ) : null}

      <form onSubmit={handleSubmit} className="mt-6 panel p-6 space-y-4" noValidate>
        {error ? <Notice tone="error">{error}</Notice> : null}
        <div>
          <label className="label" htmlFor="register-name">
            Display name <span className="font-normal text-muted">(optional)</span>
          </label>
          <input
            id="register-name"
            className="field"
            autoComplete="name"
            maxLength={80}
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor="register-email">
            Email
          </label>
          <input
            id="register-email"
            type="email"
            className="field"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="register-password">
            Password
          </label>
          <input
            id="register-password"
            type="password"
            className="field"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            minLength={8}
          />
          <p className="mt-1 text-xs text-muted">At least 8 characters.</p>
        </div>
        <button type="submit" className="btn btn-primary w-full" disabled={submitting || !isConfigured}>
          {submitting ? 'Creating account…' : 'Create account'}
        </button>
        <p className="text-sm text-muted">
          Already registered?{' '}
          <Link to="/login" className="link">
            Sign in
          </Link>
        </p>
      </form>
    </div>
  )
}
