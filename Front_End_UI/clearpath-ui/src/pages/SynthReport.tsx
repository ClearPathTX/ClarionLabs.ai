import { useState, useEffect, useCallback, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Eye, BarChart3, Megaphone, Users, DollarSign,
} from 'lucide-react'
import { synthReportApi, type AvailableTabs } from '../services/synthReportApi'
import { SynthHeader, type DatePreset } from '../components/synth-report/shared'
import { useCurrentFacility } from '../context/FacilityContext'
import { OverviewTab } from '../components/synth-report/tabs/OverviewTab'
import { GoogleAdsTab } from '../components/synth-report/tabs/GoogleAdsTab'
import { MetaAdsTab } from '../components/synth-report/tabs/MetaAdsTab'
import { SFLeadsTab } from '../components/synth-report/tabs/SFLeadsTab'
import { SFOppsTab } from '../components/synth-report/tabs/SFOppsTab'
import { useFacilityFilter } from '../hooks/useFacilityFilter'
import { FacilityFilterPicker } from '../components/facility-filter/FacilityFilterPicker'
import { FacilityFilterBanner } from '../components/facility-filter/FacilityFilterBanner'

type TabKey = 'overview' | 'google_ads' | 'meta_ads' | 'sf_leads' | 'sf_opportunities'

const TODAY = new Date()
function isoDate(d: Date) { return d.toISOString().slice(0, 10) }
function daysAgo(n: number) {
  const d = new Date(TODAY); d.setDate(d.getDate() - n); return isoDate(d)
}

const DATE_PRESETS: DatePreset[] = [
  { label: '7D',  start: daysAgo(6),  end: isoDate(TODAY) },
  { label: '14D', start: daysAgo(13), end: isoDate(TODAY) },
  { label: '30D', start: daysAgo(29), end: isoDate(TODAY) },
  { label: '90D', start: daysAgo(89), end: isoDate(TODAY) },
]

const TAB_DEFS: Array<{ key: TabKey; label: string; icon: React.ReactNode }> = [
  { key: 'overview',         label: 'Overview',   icon: <Eye />        },
  { key: 'google_ads',       label: 'Google Ads', icon: <BarChart3 />  },
  { key: 'meta_ads',         label: 'Meta Ads',   icon: <Megaphone />  },
  { key: 'sf_leads',         label: 'SF Leads',   icon: <Users />      },
  { key: 'sf_opportunities', label: 'SF Opps',    icon: <DollarSign /> },
]

export function SynthReport() {
  const [searchParams, setSearchParams] = useSearchParams()
  const reportRef = useRef<HTMLDivElement>(null)

  const [startDate, setStartDate] = useState(daysAgo(29))
  const [endDate, setEndDate] = useState(isoDate(TODAY))
  const [tabs, setTabs] = useState<AvailableTabs | null>(null)
  const [loadingTabs, setLoadingTabs] = useState(true)
  const [downloadingPdf, setDownloadingPdf] = useState(false)

  // Global facility scope (the session-level selection from FacilityContext).
  // `currentFacility` is null when scoped to "All facilities" (org-admin
  // aggregate view); otherwise it's the selected Facility object.
  const { currentFacility } = useCurrentFacility()

  // Phase 8b — per-view local override. `effective` is the scope the
  // tabs should actually read against; falls back to the global facility
  // when no `?facility=` URL param is set. Used as a React key on the
  // tab components to force a remount (and therefore a re-fetch) when
  // the user narrows or clears the local filter.
  const facilityFilter = useFacilityFilter()
  const facilityKey = facilityFilter.effective ?? currentFacility?.id ?? 'aggregate'

  const urlTab = searchParams.get('tab') as TabKey | null
  const [activeTab, setActiveTabState] = useState<TabKey | null>(urlTab)
  const setActiveTab = useCallback((tab: TabKey) => {
    setActiveTabState(tab)
    setSearchParams(prev => { prev.set('tab', tab); return prev }, { replace: true })
  }, [setSearchParams])

  useEffect(() => {
    setLoadingTabs(true)
    synthReportApi.getAvailableTabs()
      .then((t) => {
        setTabs(t)
        const anyData = t.google_ads || t.meta_ads || t.sf_leads || t.sf_opportunities
        const allTabs: TabKey[] = ['overview', 'google_ads', 'meta_ads', 'sf_leads', 'sf_opportunities']
        if (urlTab && (urlTab === 'overview' ? anyData : t[urlTab as keyof AvailableTabs])) {
          setActiveTabState(urlTab)
        } else if (anyData) {
          setActiveTab('overview')
        } else {
          const first = allTabs.find(k => k !== 'overview' && t[k as keyof AvailableTabs])
          if (first) setActiveTab(first)
        }
      })
      .catch(() => setTabs(null))
      .finally(() => setLoadingTabs(false))
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const availableTabKeys: TabKey[] = tabs
    ? [
        ...((tabs.google_ads || tabs.meta_ads || tabs.sf_leads || tabs.sf_opportunities) ? ['overview' as TabKey] : []),
        ...(['google_ads', 'meta_ads', 'sf_leads', 'sf_opportunities'] as TabKey[]).filter(k => tabs[k as keyof AvailableTabs]),
      ]
    : []

  const visibleTabs = TAB_DEFS.filter(t => availableTabKeys.includes(t.key))

  const downloadPdf = useCallback(async () => {
    if (!reportRef.current) return
    setDownloadingPdf(true)
    try {
      const { toPng } = await import('html-to-image')
      const { default: jsPDF } = await import('jspdf')
      const dataUrl = await toPng(reportRef.current, { pixelRatio: 2, backgroundColor: '#0f172a' })
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const i = new Image(); i.onload = () => resolve(i); i.onerror = reject; i.src = dataUrl
      })
      const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' })
      const pdfW = pdf.internal.pageSize.getWidth()
      const pdfH = pdf.internal.pageSize.getHeight()
      const imgH = pdfW * (img.height / img.width)
      if (imgH <= pdfH) {
        pdf.addImage(dataUrl, 'PNG', 0, 0, pdfW, imgH)
      } else {
        const srcCanvas = document.createElement('canvas')
        srcCanvas.width = img.width; srcCanvas.height = img.height
        srcCanvas.getContext('2d')!.drawImage(img, 0, 0)
        const pageHeightPx = img.width * (pdfH / pdfW)
        let offsetY = 0; let page = 0
        while (offsetY < img.height) {
          if (page > 0) pdf.addPage()
          const sliceH = Math.min(pageHeightPx, img.height - offsetY)
          const slice = document.createElement('canvas')
          slice.width = img.width; slice.height = sliceH
          slice.getContext('2d')!.drawImage(srcCanvas, 0, offsetY, img.width, sliceH, 0, 0, img.width, sliceH)
          pdf.addImage(slice.toDataURL('image/png'), 'PNG', 0, 0, pdfW, pdfW * (sliceH / img.width))
          offsetY += sliceH; page++
        }
      }
      pdf.save(`SynthReport_${activeTab ?? 'overview'}_${startDate}_${endDate}.pdf`)
    } catch (err) {
      console.error('PDF generation failed', err)
    } finally {
      setDownloadingPdf(false)
    }
  }, [startDate, endDate, activeTab])

  return (
    <div ref={reportRef} className="syn-page">
      <SynthHeader
        presets={DATE_PRESETS}
        startDate={startDate}
        endDate={endDate}
        onPresetClick={(s, e) => { setStartDate(s); setEndDate(e) }}
        onStartDateChange={setStartDate}
        onEndDateChange={setEndDate}
        onDownloadPdf={downloadPdf}
        pdfDisabled={loadingTabs}
        pdfLoading={downloadingPdf}
        tabs={visibleTabs}
        activeTab={activeTab ?? ''}
        onTabChange={(k) => setActiveTab(k as TabKey)}
        facilityName={currentFacility?.name ?? null}
      />

      {/* Per-view facility filter — picker + banner. Hidden entirely
          for single-facility users; banner only renders when the local
          override differs from the global selector. */}
      {(facilityFilter.showPicker || facilityFilter.isOverride) && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            margin: '12px 0',
            flexWrap: 'wrap',
          }}
        >
          {facilityFilter.isOverride && (
            <FacilityFilterBanner style={{ flex: 1, minWidth: 280 }} />
          )}
          <div style={{ marginLeft: 'auto' }}>
            <FacilityFilterPicker />
          </div>
        </div>
      )}

      {loadingTabs && <div className="syn-loading">Loading…</div>}

      {!loadingTabs && availableTabKeys.length === 0 && (
        <div className="syn-slab">
          <div className="syn-empty">
            <div className="syn-empty-title">No data sources connected</div>
            <div className="syn-empty-body">Connect Google Ads, Meta Ads, or Salesforce to see your reports.</div>
          </div>
        </div>
      )}

      {!loadingTabs && availableTabKeys.length > 0 && (
        <>
          {/*
            `key={facilityKey}` re-mounts the active tab when the facility
            scope changes — the tab components don't (yet) re-fetch on
            their own when the facility flips, and the API client doesn't
            yet propagate `X-Facility-Id`. Once the Phase 3.5 substrate
            lands those become pull-based and the key remount is harmless.
          */}
          {activeTab === 'overview'         && <OverviewTab   key={facilityKey} startDate={startDate} endDate={endDate} />}
          {activeTab === 'google_ads'       && <GoogleAdsTab  key={facilityKey} startDate={startDate} endDate={endDate} />}
          {activeTab === 'meta_ads'         && <MetaAdsTab    key={facilityKey} startDate={startDate} endDate={endDate} />}
          {activeTab === 'sf_leads'         && <SFLeadsTab    key={facilityKey} startDate={startDate} endDate={endDate} />}
          {activeTab === 'sf_opportunities' && <SFOppsTab     key={facilityKey} startDate={startDate} endDate={endDate} />}
        </>
      )}
    </div>
  )
}
