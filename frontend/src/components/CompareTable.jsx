import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { COMPARE_ROWS, METRIC_GROUPS, formatMetric, valueTone, winnerFundIds } from '../lib/metrics'
import { TONE_CLASS, formatNav } from '../lib/format'

export default function CompareTable({ comparison }) {
  const funds = comparison?.funds || []
  if (!funds.length) return null

  return (
    <div className="panel overflow-x-auto">
      <table className="data-table min-w-[640px]">
        <caption className="sr-only">Side-by-side historical metrics for selected funds</caption>
        <thead>
          <tr>
            <th scope="col" className="sticky left-0 bg-panel min-w-[190px]">Metric</th>
            {funds.map((item) => (
              <th key={item.fund.id} scope="col" className="min-w-[170px] align-top">
                <Link to={`/funds/${item.fund.id}`} className="link inline-flex items-start gap-1 font-semibold text-ink">
                  <span>{item.fund.scheme_name}</span>
                  <ArrowUpRight size={13} className="mt-1 shrink-0" aria-hidden="true" />
                </Link>
                <span className="mt-0.5 block text-[0.72rem] font-normal text-muted">
                  {item.fund.amc_name || 'AMC not listed'} · #{item.fund.scheme_code}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {METRIC_GROUPS.map((group) => {
            const rows = COMPARE_ROWS.filter((row) => row.group === group.key)
            return (
              <FragmentRows key={group.key} group={group} rows={rows} funds={funds} comparison={comparison} />
            )
          })}
        </tbody>
      </table>
      <div className="border-t border-line px-4 py-3 text-xs text-muted">
        Highlighted cells mark the best factual historical value in that row among these funds only. That is a data
        summary, not a recommendation. Hover a metric name for its definition.
      </div>
    </div>
  )
}

function FragmentRows({ group, rows, funds, comparison }) {
  return (
    <>
      <tr>
        <th
          scope="colgroup"
          colSpan={funds.length + 1}
          className="bg-[#e6eeea] text-[0.72rem] uppercase tracking-wide text-ink-soft py-1.5"
        >
          {group.label}
        </th>
      </tr>
      {rows.map((row) => {
        const winners = winnerFundIds(comparison.highlights, row.key)
        return (
          <tr key={row.key}>
            <th scope="row" className="sticky left-0 bg-panel text-left font-medium text-ink" title={row.hint}>
              {row.label}
            </th>
            {funds.map((item) => {
              const value = row.get(item)
              const isWinner = winners.has(item.fund.id)
              const display = row.key === 'latest_nav' ? formatNav(value) : formatMetric(row, value)
              return (
                <td
                  key={item.fund.id}
                  className={`num ${row.tone ? TONE_CLASS[valueTone(row, value)] : ''} ${
                    isWinner ? 'bg-brass-soft/70 font-semibold' : ''
                  }`}
                  title={isWinner ? 'Best historical value in this row among the selected funds (factual, not a recommendation)' : undefined}
                >
                  {display}
                </td>
              )
            })}
          </tr>
        )
      })}
    </>
  )
}
