import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  Bookmark,
  Bot,
  Compass,
  LayoutGrid,
  LogIn,
  LogOut,
  Menu,
  Scale,
  UserRound,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api, apiPaths } from '../lib/api'
import { Disclaimer, StatusDot } from './ui'

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Overview', icon: LayoutGrid },
  { to: '/funds', label: 'Fund explorer', icon: Compass },
  { to: '/compare', label: 'Compare', icon: Scale },
  { to: '/ask', label: 'Ask AI', icon: Bot },
  { to: '/saved', label: 'Saved comparisons', icon: Bookmark, requiresAuth: true },
  { to: '/profile', label: 'Profile', icon: UserRound, requiresAuth: true },
]

function Wordmark() {
  return (
    <Link to="/" className="flex items-center gap-2.5 no-underline text-paper" aria-label="FundLens home">
      <svg viewBox="0 0 32 32" className="h-8 w-8 shrink-0" aria-hidden="true">
        <rect width="32" height="32" rx="6" fill="#123f3b" />
        <path d="M6 21 L12 15 L17 18 L26 8" fill="none" stroke="#c9972b" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="26" cy="8" r="2.4" fill="#eef3f0" />
      </svg>
      <span className="font-display text-[1.35rem] font-bold tracking-tight">FundLens</span>
    </Link>
  )
}

function SidebarContent({ onNavigate }) {
  const { isAuthenticated, user, signOut } = useAuth()
  const items = NAV_ITEMS.filter((item) => !item.requiresAuth || isAuthenticated)
  return (
    <div className="flex h-full flex-col">
      <div className="px-5 pt-6 pb-5">
        <Wordmark />
        <p className="mt-2 text-[0.78rem] leading-snug text-[#a8c4bc]">
          Mutual fund evidence, drawn straight from NAV history.
        </p>
      </div>
      <nav className="flex-1 px-3" aria-label="Primary">
        <ul className="space-y-0.5">
          {items.map(({ to, label, icon: Icon }) => (
            <li key={to}>
              <NavLink
                to={to}
                onClick={onNavigate}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-[4px] px-3 py-2 text-sm no-underline transition-colors ${
                    isActive ? 'bg-[#1b504a] text-paper font-semibold' : 'text-[#c9dcd6] hover:bg-[#153f3b] hover:text-paper'
                  }`
                }
              >
                <Icon size={16} aria-hidden="true" />
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="border-t border-[#22504b] px-5 py-4 text-sm">
        {isAuthenticated ? (
          <div>
            <p className="truncate text-[0.8rem] text-[#a8c4bc]">Signed in as</p>
            <p className="truncate font-medium text-paper">{user?.displayName || user?.email || 'Account'}</p>
            <button type="button" onClick={signOut} className="mt-2 inline-flex items-center gap-1.5 text-[0.8rem] text-[#c9dcd6] hover:text-paper cursor-pointer bg-transparent border-0 p-0">
              <LogOut size={14} aria-hidden="true" /> Sign out
            </button>
          </div>
        ) : (
          <Link to="/login" onClick={onNavigate} className="inline-flex items-center gap-1.5 text-[#e8d5a8] hover:text-paper no-underline">
            <LogIn size={15} aria-hidden="true" /> Sign in to save work
          </Link>
        )}
      </div>
    </div>
  )
}

function LiveStrip() {
  const [health, setHealth] = useState(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    api
      .get(apiPaths.health, { timeout: 8000 })
      .then((response) => {
        if (active) setHealth(response.data)
      })
      .catch(() => {
        if (active) setFailed(true)
      })
    return () => {
      active = false
    }
  }, [])

  const dbOk = health?.database?.status === 'ok'
  const aiReady = Boolean(health?.ai?.configured)
  return (
    <div className="hidden border-b border-line bg-panel/70 px-6 py-2 text-xs text-muted md:flex md:items-center md:gap-5">
      <span className="flex items-center gap-1.5">
        <StatusDot tone={failed ? 'bad' : dbOk ? 'ok' : 'warn'} />
        {failed ? 'API unreachable' : dbOk ? 'NAV database connected' : health ? 'Database degraded' : 'Checking data link…'}
      </span>
      <span className="flex items-center gap-1.5">
        <StatusDot tone={failed ? 'neutral' : aiReady ? 'ok' : 'warn'} />
        {aiReady ? `AI explainer ready (${health.ai.provider})` : 'AI explainer needs a provider key'}
      </span>
      <span className="ml-auto hidden lg:inline">Educational analytics, not investment advice</span>
    </div>
  )
}

export default function Layout() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()

  useEffect(() => {
    setMobileOpen(false)
  }, [location.pathname])

  return (
    <div className="min-h-screen bg-paper lg:grid lg:grid-cols-[236px_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-ink focus:px-3 focus:py-2 focus:text-paper"
      >
        Skip to content
      </a>
      <aside className="hidden bg-ink lg:sticky lg:top-0 lg:block lg:h-screen">
        <SidebarContent />
      </aside>

      <div className="min-w-0">
        <div className="flex items-center justify-between bg-ink px-4 py-3 text-paper lg:hidden">
          <Wordmark />
          <button
            type="button"
            className="rounded p-2 text-paper hover:bg-[#1b504a] cursor-pointer bg-transparent border-0"
            aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((open) => !open)}
          >
            {mobileOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
        {mobileOpen ? (
          <div className="bg-ink lg:hidden">
            <SidebarContent onNavigate={() => setMobileOpen(false)} />
          </div>
        ) : null}

        <LiveStrip />
        <main id="main" className="mx-auto w-full max-w-6xl px-4 py-7 md:px-8 md:py-9">
          <Outlet />
          <Disclaimer />
        </main>
      </div>
    </div>
  )
}
