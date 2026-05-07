import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts'
import type { LandingPageTrendPoint } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { fmtCompact } from '../shared/format'

interface Props {
  data: LandingPageTrendPoint[]
  loading?: boolean
  error?: string | null
}

export const LandingPageTrendPanel = ({ data, loading, error }: Props) => {
  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Daily traffic &amp; conversions</h3>
          <p>Sessions (bars) and conversions (line) for this landing page</p>
        </div>
      </div>
      {loading && <PanelLoading height={240} />}
      {error && <PanelError message={error} />}
      {!loading && !error && data.length === 0 && <PanelEmpty />}
      {!loading && !error && data.length > 0 && (
        <ResponsiveContainer width="100%" height={260}>
          <ComposedChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--hairline)" vertical={false} />
            <XAxis
              dataKey="date"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={(v: string) => v.slice(5)}
            />
            <YAxis
              yAxisId="left"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={fmtCompact}
            />
            <YAxis
              yAxisId="right"
              orientation="right"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={fmtCompact}
            />
            <Tooltip
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--hairline-2)',
                borderRadius: 10,
                color: 'var(--ink)',
                fontSize: 12,
              }}
            />
            <Legend wrapperStyle={{ fontSize: 11, color: 'var(--ink-soft)' }} />
            <Bar
              yAxisId="left"
              dataKey="sessions"
              name="Sessions"
              fill="var(--accent)"
              opacity={0.65}
              radius={[3, 3, 0, 0]}
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="conversions"
              name="Conversions"
              stroke="var(--ok)"
              strokeWidth={2}
              dot={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
