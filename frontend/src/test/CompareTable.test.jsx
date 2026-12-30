import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import CompareTable from '../components/CompareTable.jsx'

const COMPARISON = {
  funds: [
    {
      fund: { id: 'f1', scheme_code: 1001, scheme_name: 'Alpha Large Cap Fund', amc_name: 'Alpha MF', latest_nav: 123.45, latest_nav_date: '2026-12-29' },
      summary: { return_1y: 0.18, cagr_3y: 0.15, cagr_5y: 0.14, volatility_3y: 0.13, sharpe_3y: 1.1, max_drawdown_3y: -0.11, rolling_3y_pct_positive: 0.96 },
      metrics: {},
    },
    {
      fund: { id: 'f2', scheme_code: 2002, scheme_name: 'Beta Flexi Cap Fund', amc_name: 'Beta MF', latest_nav: 54.2, latest_nav_date: '2026-12-29' },
      summary: { return_1y: 0.11, cagr_3y: 0.12, cagr_5y: null, volatility_3y: 0.16, sharpe_3y: 0.8, max_drawdown_3y: -0.18 },
      metrics: {},
    },
  ],
  highlights: {
    highest_3y_cagr: { label: 'Highest 3Y CAGR', value: 0.15, funds: [{ fund_id: 'f1', scheme_code: 1001, scheme_name: 'Alpha Large Cap Fund' }] },
    lowest_volatility_3y: { label: 'Lowest 3Y volatility', value: 0.13, funds: [{ fund_id: 'f1', scheme_code: 1001, scheme_name: 'Alpha Large Cap Fund' }] },
  },
  generated_at: '2026-12-29T10:00:00Z',
  source: 'FundLens analytics engine',
  disclaimer: 'Educational information only.',
}

function renderTable() {
  return render(
    <MemoryRouter>
      <CompareTable comparison={COMPARISON} />
    </MemoryRouter>,
  )
}

describe('CompareTable', () => {
  it('renders one column per fund with formatted metrics', () => {
    renderTable()
    expect(screen.getByRole('link', { name: /Alpha Large Cap Fund/ })).toHaveAttribute('href', '/funds/f1')
    expect(screen.getByRole('link', { name: /Beta Flexi Cap Fund/ })).toHaveAttribute('href', '/funds/f2')
    expect(screen.getAllByText('+15.00%').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('13.00%').length).toBeGreaterThanOrEqual(1) // 3Y volatility of Alpha
    expect(screen.getAllByText('₹123.45').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('96.0%').length).toBeGreaterThanOrEqual(1)
  })

  it('marks only the factual row leader and handles missing values', () => {
    renderTable()
    const winnerCell = screen.getAllByText('+15.00%')[0].closest('td')
    expect(winnerCell).toHaveClass('bg-brass-soft/70')
    const runnerUp = screen.getAllByText('+12.00%')[0].closest('td')
    expect(runnerUp).not.toHaveClass('bg-brass-soft/70')
    // Beta has no 5Y CAGR: the 5Y CAGR row shows a dash for it, not a crash.
    const dashCells = screen.getAllByText('—')
    expect(dashCells.length).toBeGreaterThan(0)
  })
})
