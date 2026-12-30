import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import LandingPage from '../pages/LandingPage.jsx'

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    api: {
      get: vi.fn().mockResolvedValue({
        data: {
          stats: { total_funds: 14314, funds_with_history: 60, nav_observations: 73877, latest_nav_date: '2026-12-29' },
        },
      }),
    },
  }
})

describe('LandingPage', () => {
  it('shows the value proposition, data snapshot and primary calls to action', async () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { level: 1, name: /See what a fund has actually done/i })).toBeInTheDocument()
    expect(await screen.findByText('14,314')).toBeInTheDocument()
    expect(screen.getByText('60')).toBeInTheDocument()
    expect(screen.getByText('73,877')).toBeInTheDocument()
    expect(screen.getByText('29 Dec 2026')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Explore funds/i })[0]).toHaveAttribute('href', '/funds')
    expect(screen.getByRole('link', { name: /Compare side by side/i })).toHaveAttribute('href', '/compare')
  })
})
