import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { formatDate, formatNav } from '../lib/format'

export const SERIES_COLORS = ['#0e2f2c', '#a97a1f', '#0f6b66', '#b33a2b', '#4c3f9e', '#17714a']

function NavTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded border border-line-strong bg-panel px-3 py-2 text-xs shadow-sm">
      <p className="font-semibold mb-1">{formatDate(label)}</p>
      {payload.map((entry) => (
        <p key={entry.dataKey} className="num" style={{ color: entry.color }}>
          {entry.name}: {formatNav(entry.value)}
        </p>
      ))}
    </div>
  )
}

export function NavChart({ items, height = 280 }) {
  const data = (items || []).map((point) => ({ date: point.date, nav: point.nav }))
  if (!data.length) return null
  const values = data.map((d) => d.nav)
  const min = Math.min(...values)
  const max = Math.max(...values)
  const pad = (max - min) * 0.08 || Math.max(max * 0.02, 0.1)

  return (
    <div style={{ width: '100%', height }} role="img" aria-label="NAV history chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
          <CartesianGrid stroke="#dbe5e1" strokeDasharray="2 4" vertical={false} />
          <XAxis
            dataKey="date"
            tickFormatter={(value) => formatDate(value).slice(3)}
            tick={{ fontSize: 11, fill: '#4f6b65' }}
            minTickGap={48}
            tickLine={false}
            axisLine={{ stroke: '#9db4ad' }}
          />
          <YAxis
            domain={[min - pad, max + pad]}
            tickFormatter={(value) => Number(value).toFixed(2)}
            tick={{ fontSize: 11, fill: '#4f6b65' }}
            width={58}
            tickLine={false}
            axisLine={false}
            tickCount={5}
          />
          <Tooltip content={<NavTooltip />} />
          <Line type="monotone" dataKey="nav" name="NAV" stroke="#0e2f2c" strokeWidth={2} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

export function NormalizedNavChart({ series, height = 320 }) {
  const byDate = new Map()
  for (const line of series || []) {
    const points = [...(line.points || [])].sort((a, b) => (a.date < b.date ? -1 : 1))
    const base = points[0]?.nav
    if (!base) continue
    for (const point of points) {
      const entry = byDate.get(point.date) || { date: point.date }
      entry[line.id] = (point.nav / base) * 100
      byDate.set(point.date, entry)
    }
  }
  const data = [...byDate.values()].sort((a, b) => (a.date < b.date ? -1 : 1))
  if (!data.length) return null

  return (
    <div style={{ width: '100%', height }} role="img" aria-label="Normalised NAV comparison chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
          <CartesianGrid stroke="#dbe5e1" strokeDasharray="2 4" vertical={false} />
          <XAxis
            dataKey="date"
            tickFormatter={(value) => formatDate(value).slice(3)}
            tick={{ fontSize: 11, fill: '#4f6b65' }}
            minTickGap={56}
            tickLine={false}
            axisLine={{ stroke: '#9db4ad' }}
          />
          <YAxis tick={{ fontSize: 11, fill: '#4f6b65' }} width={48} tickLine={false} axisLine={false} tickCount={5} />
          <Tooltip
            formatter={(value, name) => [Number(value).toFixed(1), name]}
            labelFormatter={(label) => formatDate(label)}
            contentStyle={{ borderRadius: 4, borderColor: '#9db4ad', fontSize: 12 }}
          />
          <Legend wrapperStyle={{ fontSize: 12, paddingTop: 8 }} />
          {(series || []).map((line, index) => (
            <Line
              key={line.id}
              type="monotone"
              dataKey={line.id}
              name={line.name}
              stroke={SERIES_COLORS[index % SERIES_COLORS.length]}
              strokeWidth={1.8}
              dot={false}
              connectNulls
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
