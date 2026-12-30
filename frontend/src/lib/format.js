const numberFormatter = new Intl.NumberFormat('en-IN')

function isNum(value) {
  return value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
}

export function formatPercent(value, { digits = 2, signed = false } = {}) {
  if (!isNum(value)) return '—'
  const pct = Number(value) * 100
  const sign = signed && pct > 0 ? '+' : ''
  return `${sign}${pct.toFixed(digits)}%`
}

export function formatRatio(value, { digits = 2 } = {}) {
  if (!isNum(value)) return '—'
  return Number(value).toFixed(digits)
}

export function formatNav(value) {
  if (!isNum(value)) return '—'
  return `₹${Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`
}

export function formatNumber(value) {
  if (!isNum(value)) return '—'
  return numberFormatter.format(Number(value))
}

export function formatDate(value) {
  if (!value) return '—'
  const date = new Date(`${value}`.length <= 10 ? `${value}T00:00:00` : value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function truncate(text, max = 120) {
  if (!text) return ''
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

export function fundDisplayName(fund) {
  return fund?.fund_name || fund?.scheme_name || `Scheme ${fund?.scheme_code ?? ''}`
}

export function toneFor(value) {
  if (!isNum(value)) return 'neutral'
  const num = Number(value)
  if (num > 0) return 'up'
  if (num < 0) return 'down'
  return 'neutral'
}

export const TONE_CLASS = {
  up: 'text-up',
  down: 'text-down',
  neutral: 'text-ink',
}
