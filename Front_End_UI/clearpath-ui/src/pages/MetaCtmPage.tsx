import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Activity, Settings as SettingsIcon, Webhook, AlertCircle, Check } from 'lucide-react'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { MetaFormsSettings } from './MetaFormsSettings'
import { MonitoringDashboard } from './metaCtm/MonitoringDashboard'
import { FormLeadsView } from './metaCtm/FormLeadsView'
import { ManualSyncModal } from './metaCtm/ManualSyncModal'
import { metaFormsApi, type MetaForm } from '../services/metaFormsApi'

type SubTab = 'configuration' | 'monitoring' | 'leads'

const TABS: { id: SubTab; label: string; Icon: typeof Webhook }[] = [
  { id: 'configuration', label: 'Configuration', Icon: SettingsIcon },
  { id: 'monitoring', label: 'Monitoring', Icon: Activity },
  { id: 'leads', label: 'Leads', Icon: Webhook },
]

export const MetaCtmPage = () => {
  const [searchParams, setSearchParams] = useSearchParams()
  const initialTab = (searchParams.get('tab') as SubTab) || 'configuration'
  const initialFormId = searchParams.get('form') || null

  const [activeTab, setActiveTab] = useState<SubTab>(initialTab)
  const [selectedFormId, setSelectedFormId] = useState<string | null>(initialFormId)
  const [forms, setForms] = useState<MetaForm[]>([])
  const [formsLoaded, setFormsLoaded] = useState(false)
  const [syncModalFormId, setSyncModalFormId] = useState<string | null>(null)
  const [flash, setFlash] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)
  // Bumped after manual sync queues so the active view refetches without
  // waiting for its 30s poll. Each view picks the bump up via a useEffect.
  const [refreshSignal, setRefreshSignal] = useState(0)

  // Keep URL in sync with active tab + selected form so deep links work.
  useEffect(() => {
    const next = new URLSearchParams(searchParams)
    next.set('tab', activeTab)
    if (activeTab === 'leads' && selectedFormId) {
      next.set('form', selectedFormId)
    } else {
      next.delete('form')
    }
    setSearchParams(next, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab, selectedFormId])

  // Load forms once so the sync modal + leads view can reference form metadata.
  const loadForms = async () => {
    try {
      const data = await metaFormsApi.listForms()
      setForms(data)
      setFormsLoaded(true)
    } catch (e: any) {
      setFlash({ kind: 'error', text: e?.message || 'Failed to load forms' })
    }
  }
  useEffect(() => {
    loadForms()
  }, [])

  useEffect(() => {
    if (!flash) return
    const t = setTimeout(() => setFlash(null), flash.kind === 'error' ? 6000 : 4000)
    return () => clearTimeout(t)
  }, [flash])

  const formById = (id: string | null) => forms.find((f) => f.form_id === id) || null

  const handleOpenLeads = (formId: string) => {
    setSelectedFormId(formId)
    setActiveTab('leads')
  }

  const handleOpenManualSync = (formId: string) => {
    setSyncModalFormId(formId)
    // Refresh form metadata in the background so the modal sees the latest
    // forwarding_enabled / ctm_receiver_url state. Without this, toggling
    // forwarding ON in Configuration and then clicking Manual sync from the
    // Monitoring tab would render the "Override disabled forwarding" prompt
    // even though forwarding is actually on.
    loadForms()
  }

  const syncModalForm = formById(syncModalFormId)
  const leadsForm = formById(selectedFormId)

  return (
    <div className="min-h-screen bg-(--canvas)">
      <GlobalNav module={{ title: 'Meta → CTM', path: '/meta-ctm' }} />

      <main className="max-w-[1600px] mx-auto px-8 py-8">
        {/* Flash banner */}
        {flash && flash.kind === 'success' && (
          <div className="mb-4 p-3 bg-(--ok-soft) border border-(--ok-line) rounded-xl text-(--ok) flex items-center gap-2 text-sm">
            <Check className="w-4 h-4" />
            {flash.text}
          </div>
        )}
        {flash && flash.kind === 'error' && (
          <div className="mb-4 p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) flex items-center gap-2 text-sm">
            <AlertCircle className="w-4 h-4" />
            {flash.text}
          </div>
        )}

        {/* Header */}
        <div className="mb-6">
          <h1 className="text-2xl font-semibold text-(--ink)">Meta Forms → CTM</h1>
          <p className="text-sm text-(--ink-mute) mt-1">
            Configure FormReactor mappings, monitor transfer health, and inspect per-lead delivery.
          </p>
        </div>

        {/* Sub-tabs */}
        <div className="border-b border-(--hairline) mb-5">
          <nav className="flex gap-1">
            {TABS.map((tab) => {
              const Icon = tab.Icon
              const active = activeTab === tab.id
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`flex items-center gap-2 px-4 py-2.5 text-sm border-b-2 -mb-px transition-colors ${
                    active
                      ? 'border-(--accent) text-(--accent)'
                      : 'border-transparent text-(--ink-mute) hover:text-(--ink)'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  {tab.label}
                </button>
              )
            })}
          </nav>
        </div>

        {/* Tab content */}
        {activeTab === 'configuration' && (
          <MetaFormsSettings
            onFlash={(kind, text) => {
              setFlash({ kind, text })
              // Configuration just changed something (toggle, link, URL) —
              // refresh parent's forms list so other tabs read the new state.
              if (kind === 'success') loadForms()
            }}
          />
        )}

        {activeTab === 'monitoring' && (
          <MonitoringDashboard
            onOpenLeads={handleOpenLeads}
            onOpenManualSync={handleOpenManualSync}
            refreshSignal={refreshSignal}
          />
        )}

        {activeTab === 'leads' && (
          <>
            {!leadsForm ? (
              <div className="bg-(--surface) border border-(--hairline) rounded-2xl p-8 text-center text-sm text-(--ink-mute)">
                {!formsLoaded
                  ? 'Loading forms…'
                  : selectedFormId
                    ? `Form ${selectedFormId} not found.`
                    : 'Pick a form from the Monitoring tab to view its leads.'}
              </div>
            ) : (
              <FormLeadsView
                form={leadsForm}
                allForms={forms}
                onBack={() => setActiveTab('monitoring')}
                onOpenManualSync={handleOpenManualSync}
                onSelectForm={(formId) => setSelectedFormId(formId)}
                refreshSignal={refreshSignal}
              />
            )}
          </>
        )}

        {/* Manual sync modal — global so it can be opened from any tab */}
        {syncModalForm && (
          <ManualSyncModal
            form={syncModalForm}
            onClose={() => setSyncModalFormId(null)}
            onSynced={(result) => {
              setSyncModalFormId(null)
              setFlash({
                kind: 'success',
                text:
                  result.message ||
                  `Queued ${result.estimated_leads} lead(s) for re-forwarding`,
              })
              // Tell the active view to refetch — the endpoint already
              // marked the leads queued synchronously, so the UI will show
              // the new state on this refetch.
              setRefreshSignal((n) => n + 1)
            }}
          />
        )}
      </main>
    </div>
  )
}

export default MetaCtmPage
