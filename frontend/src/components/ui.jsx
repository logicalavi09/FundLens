import { AlertTriangle, Info, Loader2 } from 'lucide-react'

export function Spinner({ label = 'Loading' }) {
  return (
    <div className="flex items-center gap-2 text-muted text-sm py-6" role="status" aria-live="polite">
      <Loader2 size={16} className="animate-spin" aria-hidden="true" />
      <span>{label}…</span>
    </div>
  )
}

export function Notice({ tone = 'info', title, children, action }) {
  const styles =
    tone === 'error'
      ? 'border-down/40 bg-[#f9ece9] text-[#7d2419]'
      : tone === 'warn'
        ? 'border-brass/50 bg-brass-soft/60 text-[#5c420f]'
        : 'border-line-strong bg-panel text-ink-soft'
  const Icon = tone === 'error' || tone === 'warn' ? AlertTriangle : Info
  return (
    <div className={`rounded-[6px] border px-4 py-3 text-sm ${styles}`} role={tone === 'error' ? 'alert' : 'status'}>
      <div className="flex gap-3">
        <Icon size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          {title ? <p className="font-semibold">{title}</p> : null}
          {children ? <div className={title ? 'mt-0.5' : ''}>{children}</div> : null}
        </div>
        {action}
      </div>
    </div>
  )
}

export function EmptyState({ title, children, action }) {
  return (
    <div className="panel px-6 py-10 text-center">
      <h3 className="text-lg">{title}</h3>
      {children ? <div className="mt-2 text-sm text-muted max-w-xl mx-auto">{children}</div> : null}
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  )
}

export function PageHeader({ title, lead, children }) {
  return (
    <header className="mb-7 flex flex-col gap-4 border-b border-line pb-6 md:flex-row md:items-end md:justify-between">
      <div className="max-w-2xl">
        <h1 className="text-3xl md:text-[2.35rem]">{title}</h1>
        {lead ? <p className="mt-2 text-muted leading-relaxed">{lead}</p> : null}
      </div>
      {children ? <div className="flex flex-wrap items-center gap-2">{children}</div> : null}
    </header>
  )
}

export function Disclaimer({ compact = false }) {
  if (compact) {
    return (
      <p className="text-xs leading-relaxed text-muted">
        Educational information only. FundLens is not a SEBI-registered investment adviser and does not recommend
        buying, selling or holding any fund. Past performance does not guarantee future results.
      </p>
    )
  }
  return (
    <footer className="mt-14 border-t border-line pt-6 text-xs leading-relaxed text-muted">
      <p className="font-semibold text-ink-soft">Important disclaimer</p>
      <p className="mt-1 max-w-3xl">
        FundLens is an educational research tool. It is not a SEBI-registered investment adviser and nothing here is
        investment, tax or legal advice or a recommendation to buy, sell or hold any mutual fund. All figures are
        computed from publicly available AMFI NAV history; verify scheme details from the official AMFI or AMC
        documents before making any decision. Past performance does not guarantee future results.
      </p>
    </footer>
  )
}

export function StatusDot({ tone = 'neutral' }) {
  const color = tone === 'ok' ? 'bg-up' : tone === 'warn' ? 'bg-brass' : tone === 'bad' ? 'bg-down' : 'bg-line-strong'
  return <span className={`inline-block h-2 w-2 rounded-full ${color}`} aria-hidden="true" />
}
