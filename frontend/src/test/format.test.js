import { describe, expect, it } from 'vitest'
import { formatDate, formatNav, formatPercent, formatRatio, fundDisplayName, truncate } from '../lib/format'
import { COMPARE_ROWS, formatMetric, winnerFundIds } from '../lib/metrics'
import { comparisonToCsv, highlightLeaders } from '../lib/export'

describe('format helpers', () => {
  it('formats decimal fractions as percentages with optional sign', () => {
    expect(formatPercent(0.1234)).toBe('12.34%')
    expect(formatPercent(0.1234, { signed: true })).toBe('+12.34%')
    expect(formatPercent(-0.05, { signed: true })).toBe('-5.00%')
    expect(formatPercent(0.955, { digits: 1 })).toBe('95.5%')
    expect(formatPercent(null)).toBe('—')
    expect(formatPercent(undefined)).toBe('—')
    expect(formatPercent(Number.NaN)).toBe('—')
  })

  it('formats ratios, NAV values and dates', () => {
    expect(formatRatio(1.2345)).toBe('1.23')
    expect(formatRatio(null)).toBe('—')
    expect(formatNav(1234.5)).toBe('₹1,234.50')
    expect(formatNav(null)).toBe('—')
    expect(formatDate('2026-12-29')).toBe('29 Dec 2026')
    expect(formatDate(null)).toBe('—')
  })

  it('derives a display name and truncates long text', () => {
    expect(fundDisplayName({ fund_name: 'Short name', scheme_name: 'Long scheme name' })).toBe('Short name')
    expect(fundDisplayName({ scheme_name: 'Long scheme name' })).toBe('Long scheme name')
    expect(fundDisplayName({ scheme_code: 42 })).toBe('Scheme 42')
    expect(truncate('abcdefghij', 5)).toBe('abcd…')
  })
})

describe('metric formatting and winner detection', () => {
  const row = COMPARE_ROWS.find((item) => item.key === 'cagr_3y')

  it('formats signed percentage rows', () => {
    expect(formatMetric(row, 0.1234)).toBe('+12.34%')
    expect(formatMetric(row, -0.02)).toBe('-2.00%')
  })

  it('returns the winning fund ids for a highlighted row', () => {
    const highlights = {
      highest_3y_cagr: {
        label: 'Highest 3Y CAGR',
        funds: [
          { fund_id: 'a', scheme_name: 'A', scheme_code: 1 },
          { fund_id: 'b', scheme_name: 'B', scheme_code: 2 },
        ],
      },
    }
    const winners = winnerFundIds(highlights, 'cagr_3y')
    expect([...winners].sort()).toEqual(['a', 'b'])
    expect(winnerFundIds(highlights, 'volatility_3y').size).toBe(0)
    expect(winnerFundIds(null, 'cagr_3y').size).toBe(0)
  })
})

const SAMPLE = {
  funds: [
    {
      fund: { id: 'f1', scheme_code: 1001, scheme_name: 'Alpha Large Cap Fund', amc_name: 'Alpha MF', latest_nav: 123.45, latest_nav_date: '2026-12-29' },
      summary: { return_1y: 0.18, cagr_3y: 0.15, cagr_5y: 0.14, volatility_3y: 0.13, sharpe_3y: 1.1, max_drawdown_3y: -0.11 },
      metrics: {},
    },
    {
      fund: { id: 'f2', scheme_code: 2002, scheme_name: 'Beta Flexi Cap Fund', amc_name: 'Beta MF', latest_nav: 54.2, latest_nav_date: '2026-12-29' },
      summary: { return_1y: 0.11, cagr_3y: 0.12, cagr_5y: 0.13, volatility_3y: 0.16, sharpe_3y: 0.8, max_drawdown_3y: -0.18 },
      metrics: {},
    },
  ],
  highlights: {
    highest_3y_cagr: { label: 'Highest 3Y CAGR', window: '3Y', metric: 'cagr', value: 0.15, funds: [{ fund_id: 'f1', scheme_code: 1001, scheme_name: 'Alpha Large Cap Fund' }] },
    lowest_volatility_3y: { label: 'Lowest 3Y volatility', window: '3Y', metric: 'volatility', value: 0.13, funds: [{ fund_id: 'f1', scheme_code: 1001, scheme_name: 'Alpha Large Cap Fund' }] },
  },
  generated_at: '2026-12-29T10:00:00Z',
  source: 'FundLens analytics engine',
  disclaimer: 'Educational information only.',
}

describe('comparison export helpers', () => {
  it('builds a CSV with one column per fund and NA for missing values', () => {
    const csv = comparisonToCsv(SAMPLE)
    const lines = csv.split('\n')
    expect(lines[0]).toBe('Metric,Alpha Large Cap Fund (1001),Beta Flexi Cap Fund (2002)')
    const cagrLine = lines.find((line) => line.startsWith('3Y CAGR,'))
    expect(cagrLine).toBe('3Y CAGR,15.000,12.000')
    const volLine = lines.find((line) => line.startsWith('1Y volatility,'))
    expect(volLine).toBe('1Y volatility,NA,NA')
    expect(csv).toContain('Educational information only.')
  })

  it('flattens highlights into labelled leaders', () => {
    const leaders = highlightLeaders(SAMPLE)
    expect(leaders.map((leader) => leader.label)).toEqual(['Highest 3Y CAGR', 'Lowest 3Y volatility'])
    expect(leaders[0].funds[0].scheme_name).toBe('Alpha Large Cap Fund')
  })
})
