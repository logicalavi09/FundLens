import { COMPARE_ROWS, formatMetric, HIGHLIGHT_FOR_ROW } from './metrics'

function csvCell(value) {
  const text = value === null || value === undefined ? '' : String(value)
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

export function comparisonToCsv(comparison) {
  const funds = comparison?.funds || []
  const header = ['Metric', ...funds.map((item) => `${item.fund.scheme_name} (${item.fund.scheme_code})`)]
  const rows = [header]
  for (const row of COMPARE_ROWS) {
    const cells = funds.map((item) => {
      const value = row.get(item)
      if (value === null || value === undefined) return 'NA'
      if (row.format === 'nav' || row.format === 'ratio') return formatMetric(row, value).replace('₹', '').replace('%', '')
      return (Number(value) * 100).toFixed(3)
    })
    rows.push([row.label, ...cells])
  }
  const notes = [
    [],
    ['Generated at', comparison?.generated_at || ''],
    ['Source', comparison?.source || ''],
    ['Disclaimer', comparison?.disclaimer || 'Educational information only; not investment advice.'],
  ]
  return [...rows, ...notes].map((line) => line.map(csvCell).join(',')).join('\n')
}

export function downloadText(filename, text, mime = 'text/csv;charset=utf-8') {
  const blob = new Blob([text], { type: mime })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

export function highlightLeaders(comparison) {
  const highlights = comparison?.highlights || {}
  return Object.entries(highlights).map(([key, highlight]) => ({
    key,
    label: highlight.label,
    value: highlight.value,
    metric: highlight.metric,
    funds: highlight.funds || [],
    usedInTable: Object.values(HIGHLIGHT_FOR_ROW).includes(key),
  }))
}
