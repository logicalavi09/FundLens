import { formatNav, formatPercent, formatRatio, toneFor } from './format'

export const COMPARE_ROWS = [
  {
    key: 'latest_nav',
    label: 'Latest NAV',
    hint: 'Most recent published NAV per unit (₹).',
    group: 'snapshot',
    format: 'nav',
    get: (item) => item.fund.latest_nav,
  },
  {
    key: 'return_1y',
    label: '1Y return',
    hint: 'Trailing one-year annualised return.',
    group: 'returns',
    get: (item) => item.summary.return_1y,
    tone: true,
  },
  {
    key: 'cagr_3y',
    label: '3Y CAGR',
    hint: 'Compound annual growth rate over three years.',
    group: 'returns',
    get: (item) => item.summary.cagr_3y,
    tone: true,
  },
  {
    key: 'cagr_5y',
    label: '5Y CAGR',
    hint: 'Compound annual growth rate over five years.',
    group: 'returns',
    get: (item) => item.summary.cagr_5y,
    tone: true,
  },
  {
    key: 'cagr_since_inception',
    label: 'CAGR since history start',
    hint: 'Annualised return across all available NAV history.',
    group: 'returns',
    get: (item) => item.summary.cagr_since_inception,
    tone: true,
  },
  {
    key: 'volatility_1y',
    label: '1Y volatility',
    hint: 'Annualised standard deviation of daily returns.',
    group: 'risk',
    get: (item) => item.summary.volatility_1y,
  },
  {
    key: 'volatility_3y',
    label: '3Y volatility',
    hint: 'Annualised standard deviation of daily returns over three years.',
    group: 'risk',
    get: (item) => item.summary.volatility_3y,
  },
  {
    key: 'volatility_5y',
    label: '5Y volatility',
    hint: 'Annualised standard deviation of daily returns over five years.',
    group: 'risk',
    get: (item) => item.summary.volatility_5y,
  },
  {
    key: 'sharpe_1y',
    label: '1Y Sharpe ratio',
    hint: 'Excess return per unit of volatility, using the configured risk-free rate.',
    group: 'risk',
    get: (item) => item.summary.sharpe_1y,
    format: 'ratio',
  },
  {
    key: 'sharpe_3y',
    label: '3Y Sharpe ratio',
    hint: 'Excess return per unit of volatility over three years.',
    group: 'risk',
    get: (item) => item.summary.sharpe_3y,
    format: 'ratio',
  },
  {
    key: 'max_drawdown_1y',
    label: '1Y max drawdown',
    hint: 'Largest peak-to-trough fall within the last year.',
    group: 'risk',
    get: (item) => item.summary.max_drawdown_1y,
    tone: true,
  },
  {
    key: 'max_drawdown_3y',
    label: '3Y max drawdown',
    hint: 'Largest peak-to-trough fall within the last three years.',
    group: 'risk',
    get: (item) => item.summary.max_drawdown_3y,
    tone: true,
  },
  {
    key: 'rolling_3y_median',
    label: 'Rolling 3Y median',
    hint: 'Median of all overlapping 3-year rolling annualised returns.',
    group: 'rolling',
    get: (item) => item.summary.rolling_3y_median,
    tone: true,
  },
  {
    key: 'rolling_3y_pct_positive',
    label: 'Rolling 3Y windows positive',
    hint: 'Share of 3-year rolling windows with a positive annualised return.',
    group: 'rolling',
    get: (item) => item.summary.rolling_3y_pct_positive,
    format: 'percent',
    digits: 1,
  },
  {
    key: 'rolling_3y_min',
    label: 'Rolling 3Y worst',
    hint: 'Weakest 3-year rolling annualised return.',
    group: 'rolling',
    get: (item) => item.summary.rolling_3y_min,
    tone: true,
  },
  {
    key: 'rolling_3y_max',
    label: 'Rolling 3Y best',
    hint: 'Strongest 3-year rolling annualised return.',
    group: 'rolling',
    get: (item) => item.summary.rolling_3y_max,
    tone: true,
  },
]

export const METRIC_GROUPS = [
  { key: 'snapshot', label: 'Snapshot' },
  { key: 'returns', label: 'Returns' },
  { key: 'risk', label: 'Risk' },
  { key: 'rolling', label: 'Rolling returns' },
]

export const HIGHLIGHT_FOR_ROW = {
  return_1y: 'highest_1y_return',
  cagr_3y: 'highest_3y_cagr',
  cagr_5y: 'highest_5y_cagr',
  volatility_3y: 'lowest_volatility_3y',
  volatility_5y: 'lowest_volatility_5y',
  sharpe_3y: 'highest_sharpe_3y',
  sharpe_5y: 'highest_sharpe_5y',
  max_drawdown_3y: 'smallest_max_drawdown_3y',
  max_drawdown_5y: 'smallest_max_drawdown_5y',
}

export function formatMetric(row, value) {
  if (row.format === 'nav') return formatNav(value)
  if (row.format === 'ratio') return formatRatio(value)
  if (row.format === 'percent') return formatPercent(value, { digits: row.digits ?? 1, signed: false })
  return formatPercent(value, { digits: 2, signed: row.tone === true })
}

export function valueTone(row, value) {
  if (!row.tone) return 'neutral'
  return toneFor(value)
}

export function winnerFundIds(highlights, rowKey) {
  const highlightKey = HIGHLIGHT_FOR_ROW[rowKey]
  const highlight = highlightKey ? highlights?.[highlightKey] : null
  if (!highlight?.funds) return new Set()
  return new Set(highlight.funds.map((fund) => fund.fund_id))
}
