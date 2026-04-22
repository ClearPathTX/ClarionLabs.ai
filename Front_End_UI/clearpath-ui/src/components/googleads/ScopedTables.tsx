import { Download } from 'lucide-react'
import { Button } from '../ui/Button'
import { formatCurrency, formatNumber } from '../../lib/utils'
import {
  googleAdsDashboardApi,
  type AdGroupRow,
  type AdRow,
  type KeywordRow,
  type SearchTermRow,
  type ConversionActionRow,
} from '../../services/googleAdsDashboardApi'

export const TableCard = ({
  title,
  children,
  onExport,
}: {
  title: string
  children: React.ReactNode
  onExport?: () => void
}) => (
  <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
    <div className="flex items-center justify-between mb-3">
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      {onExport && (
        <Button variant="secondary" size="sm" onClick={onExport}>
          <Download className="w-3 h-3 mr-1" /> CSV
        </Button>
      )}
    </div>
    <div className="overflow-x-auto">{children}</div>
  </div>
)

const EmptyRow = ({ cols, label }: { cols: number; label: string }) => (
  <tr>
    <td colSpan={cols} className="text-center text-slate-500 py-8">
      {label}
    </td>
  </tr>
)

export const AdGroupsTable = ({
  rows,
  onDrill,
}: {
  rows: AdGroupRow[]
  onDrill: (adGroupId: string) => void
}) => (
  <TableCard title="Ad Groups">
    <table className="w-full text-sm">
      <thead className="text-xs text-slate-400 border-b border-slate-800">
        <tr>
          <th className="text-left py-2 px-2">Ad Group</th>
          <th className="text-left py-2 px-2">Status</th>
          <th className="text-right py-2 px-2">Spend</th>
          <th className="text-right py-2 px-2">Clicks</th>
          <th className="text-right py-2 px-2">Impr</th>
          <th className="text-right py-2 px-2">Conv</th>
          <th className="text-right py-2 px-2">Cost/Conv</th>
          <th className="text-right py-2 px-2">CTR</th>
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 && <EmptyRow cols={8} label="No ad groups in this window." />}
        {rows.map(r => (
          <tr
            key={r.ad_group_id}
            onClick={() => onDrill(r.ad_group_id)}
            className="border-b border-slate-800/60 hover:bg-slate-800/40 cursor-pointer transition-colors"
          >
            <td className="py-2 px-2 text-cyan-300 hover:text-cyan-200">{r.ad_group_name}</td>
            <td className="py-2 px-2 text-slate-400">{r.status || '—'}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{formatCurrency(r.spend)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{formatNumber(r.clicks)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{formatNumber(r.impressions)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{r.conversions.toFixed(1)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{formatCurrency(r.cost_per_conversion)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{r.ctr.toFixed(2)}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  </TableCard>
)

export const AdsTable = ({
  rows,
  onDrill,
  showAdGroupCol = true,
}: {
  rows: AdRow[]
  onDrill: (adGroupId: string, adId: string) => void
  showAdGroupCol?: boolean
}) => (
  <TableCard title="Ads">
    <table className="w-full text-sm">
      <thead className="text-xs text-slate-400 border-b border-slate-800">
        <tr>
          <th className="text-left py-2 px-2">Headline</th>
          {showAdGroupCol && <th className="text-left py-2 px-2">Ad Group</th>}
          <th className="text-left py-2 px-2">Strength</th>
          <th className="text-right py-2 px-2">Spend</th>
          <th className="text-right py-2 px-2">Clicks</th>
          <th className="text-right py-2 px-2">Conv</th>
          <th className="text-right py-2 px-2">CTR</th>
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 && <EmptyRow cols={showAdGroupCol ? 7 : 6} label="No ads in this window." />}
        {rows.map(r => {
          const canDrill = !!r.ad_group_id
          return (
            <tr
              key={r.ad_id}
              onClick={canDrill ? () => onDrill(r.ad_group_id!, r.ad_id) : undefined}
              className={`border-b border-slate-800/60 transition-colors ${
                canDrill ? 'hover:bg-slate-800/40 cursor-pointer' : ''
              }`}
            >
              <td className={`py-2 px-2 max-w-md truncate ${canDrill ? 'text-cyan-300 hover:text-cyan-200' : 'text-slate-200'}`}>
                {r.headline || '—'}
              </td>
              {showAdGroupCol && <td className="py-2 px-2 text-slate-400">{r.ad_group_name || '—'}</td>}
              <td className="py-2 px-2 text-slate-400">{r.ad_strength || '—'}</td>
              <td className="py-2 px-2 text-right font-mono text-slate-200">{formatCurrency(r.spend)}</td>
              <td className="py-2 px-2 text-right font-mono text-slate-300">{formatNumber(r.clicks)}</td>
              <td className="py-2 px-2 text-right font-mono text-slate-200">{r.conversions.toFixed(1)}</td>
              <td className="py-2 px-2 text-right font-mono text-slate-300">{r.ctr.toFixed(2)}%</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  </TableCard>
)

export const KeywordsTable = ({
  rows,
  showAdGroupCol = true,
}: {
  rows: KeywordRow[]
  showAdGroupCol?: boolean
}) => (
  <TableCard title="Keywords" onExport={() => googleAdsDashboardApi.exportKeywordsToCSV(rows)}>
    <table className="w-full text-sm">
      <thead className="text-xs text-slate-400 border-b border-slate-800">
        <tr>
          <th className="text-left py-2 px-2">Keyword</th>
          <th className="text-left py-2 px-2">Match</th>
          {showAdGroupCol && <th className="text-left py-2 px-2">Ad Group</th>}
          <th className="text-right py-2 px-2">QS</th>
          <th className="text-right py-2 px-2">Spend</th>
          <th className="text-right py-2 px-2">Clicks</th>
          <th className="text-right py-2 px-2">Conv</th>
          <th className="text-right py-2 px-2">CTR</th>
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 && <EmptyRow cols={showAdGroupCol ? 8 : 7} label="No keywords in this window." />}
        {rows.map((r, i) => (
          <tr key={`${r.keyword_text}-${i}`} className="border-b border-slate-800/60">
            <td className="py-2 px-2 text-slate-200">{r.keyword_text}</td>
            <td className="py-2 px-2 text-slate-400">{r.match_type || '—'}</td>
            {showAdGroupCol && <td className="py-2 px-2 text-slate-400">{r.ad_group_name || '—'}</td>}
            <td className="py-2 px-2 text-right font-mono text-slate-300">{r.quality_score ?? '—'}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{formatCurrency(r.cost)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{formatNumber(r.clicks)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{r.conversions.toFixed(1)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{r.ctr.toFixed(2)}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  </TableCard>
)

export const SearchTermsTable = ({ rows }: { rows: SearchTermRow[] }) => (
  <TableCard title="Search Terms" onExport={() => googleAdsDashboardApi.exportSearchTermsToCSV(rows)}>
    <table className="w-full text-sm">
      <thead className="text-xs text-slate-400 border-b border-slate-800">
        <tr>
          <th className="text-left py-2 px-2">Search Term</th>
          <th className="text-left py-2 px-2">Matched Keyword</th>
          <th className="text-right py-2 px-2">Spend</th>
          <th className="text-right py-2 px-2">Clicks</th>
          <th className="text-right py-2 px-2">Conv</th>
          <th className="text-right py-2 px-2">CTR</th>
          <th className="text-left py-2 px-2">Flag</th>
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 && <EmptyRow cols={7} label="No search terms in this window." />}
        {rows.map((r, i) => (
          <tr key={`${r.search_term}-${i}`} className="border-b border-slate-800/60">
            <td className="py-2 px-2 text-slate-200">{r.search_term}</td>
            <td className="py-2 px-2 text-slate-400">{r.matched_keyword || '—'}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{formatCurrency(r.cost)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{formatNumber(r.clicks)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{r.conversions.toFixed(1)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-300">{r.ctr.toFixed(2)}%</td>
            <td className="py-2 px-2">
              {r.is_wasted && (
                <span className="text-xs px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 border border-rose-500/40">
                  wasted
                </span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  </TableCard>
)

export const ConversionsTable = ({ rows }: { rows: ConversionActionRow[] }) => (
  <TableCard title="Conversion Actions">
    <table className="w-full text-sm">
      <thead className="text-xs text-slate-400 border-b border-slate-800">
        <tr>
          <th className="text-left py-2 px-2">Action</th>
          <th className="text-left py-2 px-2">Category</th>
          <th className="text-left py-2 px-2">Primary</th>
          <th className="text-right py-2 px-2">Conversions</th>
          <th className="text-right py-2 px-2">Value</th>
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 && <EmptyRow cols={5} label="No conversion actions in this window." />}
        {rows.map(r => (
          <tr key={r.conversion_action_id} className="border-b border-slate-800/60">
            <td className="py-2 px-2 text-slate-200">{r.conversion_action_name}</td>
            <td className="py-2 px-2 text-slate-400">{r.category || '—'}</td>
            <td className="py-2 px-2 text-slate-400">{r.primary_for_goal ? 'Yes' : '—'}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{r.all_conversions.toFixed(1)}</td>
            <td className="py-2 px-2 text-right font-mono text-slate-200">{formatCurrency(r.all_conversions_value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </TableCard>
)
