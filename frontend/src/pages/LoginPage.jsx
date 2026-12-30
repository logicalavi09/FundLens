import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { Notice } from '../components/ui'

export default function LoginPage() {
  const { signIn, isAuthenticated, loading, isConfigured, devMode } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const from = location.state?.from || '/dashboard'

  if (!loading && isAuthenticated) return <Navigate to={from} replace />

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    if (!email.trim() || !password) {
      setError('Enter your email and password.')
      return
    }
    setSubmitting(true)
    try {
      await signIn(email.trim(), password)
      navigate(from, { replace: true })
    } catch (err) {
      setError(err.message || 'Could not sign in.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto max-w-md py-4 md:py-10">
      <h1 className="text-3xl">Sign in</h1>
      <p className="mt-2 text-muted">Save comparisons and keep your AI explainer conversations.</p>

      {!isConfigured ? (
        <div className="mt-5">
          <Notice tone="warn" title="Supabase browser auth is not configured in this build">
            Add <code>VITE_SUPABASE_URL</code> and <code>VITE_SUPABASE_ANON_KEY</code> to{' '}
            <code>frontend/.env</code> to enable sign in and registration. Browsing, comparing and one-off explanations
            work without an account.
            {devMode ? (
              <span className="mt-2 block">
                A local development token is active, so you are already signed in.{' '}
                <Link to="/dashboard" className="link font-semibold">Go to the dashboard</Link>
              </span>
            ) : null}
          </Notice>
        </div>
      ) : null}

      <form onSubmit={handleSubmit} className="mt-6 panel p-6 space-y-4" noValidate>
        {error ? <Notice tone="error">{error}</Notice> : null}
        <div>
          <label className="label" htmlFor="login-email">
            Email
          </label>
          <input
            id="login-email"
            type="email"
            className="field"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="login-password">
            Password
          </label>
          <input
            id="login-password"
            type="password"
            className="field"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </div>
        <button type="submit" className="btn btn-primary w-full" disabled={submitting || !isConfigured}>
          {submitting ? 'Signing in…' : 'Sign in'}
        </button>
        <p className="text-sm text-muted">
          New to FundLens?{' '}
          <Link to="/register" className="link">
            Create an account
          </Link>
        </p>
      </form>
    </div>
  )
}
