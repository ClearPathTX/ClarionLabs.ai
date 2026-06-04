import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Activity, Settings as SettingsIcon, Webhook, AlertCircle, Check, Plus, Trash2 } from 'lucide-react'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { MetaFormsSettings } from './MetaFormsSettings'
import { MonitoringDashboard } from './metaCtm/MonitoringDashboard'
import { FormLeadsView } from './metaCtm/FormLeadsView'
import { ManualSyncModal } from './metaCtm/ManualSyncModal'
import { ConnectCtmAccountModal } from './metaCtm/ConnectCtmAccountModal'
import { metaFormsApi, type MetaForm, type OrgCtmAccount } from '../services/metaFormsApi'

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

  // Connected CTM accounts. The default (Clearpath) account is the initial
  // filter; the user switches accounts to see other connections' reactors.
  const [accounts, setAccounts] = useState<OrgCtmAccount[]>([])
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null)
  const [connectOpen, setConnectOpen] = useState(false)

  const loadAccounts = async () => {
    try {
      const data = await metaFormsApi.listCtmAccounts()
      setAccounts(data)
      // Default the filter to the is_default account on first load.
      if (selectedAccountId === null) {
        const def = data.find((a) => a.is_default) || data[0]
        if (def) setSelectedAccountId(def.id)
      }
    } catch (e: any) {
      setFlash({ kind: 'error', text: e?.message || 'Failed to load CTM accounts' })
    }
  }
  useEffect(() => {
    loadAccounts()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const selectedAccount = accounts.find((a) => a.id === selectedAccountId) || null
  // The default account is env-backed and unscoped on the backend; pass
  // undefined so endpoints fall back to default behavior. Non-default accounts
  // pass their id to scope the query.
  const accountFilterId =
    selectedAccount && !selectedAccount.is_default ? selectedAccount.id : undefined

  const handleDisconnect = async (account: OrgCtmAccount) => {
    if (account.is_default) return
    const ok = window.confirm(
      `Disconnect "${account.name || account.ctm_account_id}"? Meta forms linked to its reactors will be unlinked and their forwarding disabled.`,
    )
    if (!ok) return
    try {
      const resp = await metaFormsApi.deleteCtmAccount(account.id)
      setFlash({
        kind: 'success',
        text: `Disconnected. ${resp.affected_forms} form(s) unlinked.`,
      })
      // Fall back to the default account view.
      const def = accounts.find((a) => a.is_default)
      setSelectedAccountId(def ? def.id : null)
      loadAccounts()
      setRefreshSignal((n) => n + 1)
    } catch (e: any) {
      setFlash({ kind: 'error', text: e?.message || 'Failed to disconnect account' })
    }
  }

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

  // Load forms so the sync modal + leads view can reference form metadata.
  // Scoped to the selected CTM account.
  const loadForms = async () => {
    try {
      const data = await metaFormsApi.listForms(accountFilterId)
      setForms(data)
      setFormsLoaded(true)
    } catch (e: any) {
      setFlash({ kind: 'error', text: e?.message || 'Failed to load forms' })
    }
  }
  useEffect(() => {
    loadForms()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountFilterId])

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

        {/* CTM account switcher — filters all three tabs by connected account. */}
        <div className="mb-5 flex items-center gap-2 flex-wrap">
          <span className="text-xs uppercase tracking-wide text-(--ink-mute) mr-1">
            CTM account
          </span>
          {accounts.map((acct) => {
            const active = acct.id === selectedAccountId
            return (
              <div key={acct.id} className="flex items-center">
                <button
                  onClick={() => setSelectedAccountId(acct.id)}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm border transition-colors ${
                    active
                      ? 'border-(--accent) text-(--accent) bg-(--accent-soft)'
                      : 'border-(--hairline) text-(--ink-mute) hover:text-(--ink)'
                  }`}
                >
                  {acct.name || acct.ctm_account_id}
                  {acct.is_default && (
                    <span className="text-[10px] uppercase opacity-70">default</span>
                  )}
                  <span className="text-[10px] opacity-60">{acct.reactor_count}</span>
                </button>
                {!acct.is_default && active && (
                  <button
                    onClick={() => handleDisconnect(acct)}
                    title="Disconnect account"
                    className="ml-1 text-(--ink-mute) hover:text-(--crit)"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            )
          })}
          <button
            onClick={() => setConnectOpen(true)}
            className="flex items-center gap-1 px-3 py-1.5 rounded-full text-sm border border-dashed border-(--hairline) text-(--ink-mute) hover:text-(--ink) hover:border-(--accent)"
          >
            <Plus className="w-3.5 h-3.5" />
            Connect account
          </button>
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
            ctmAccountId={accountFilterId}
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
            ctmAccountId={accountFilterId}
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
                ctmAccountId={accountFilterId}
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

        {/* Connect a new CTM account */}
        {connectOpen && (
          <ConnectCtmAccountModal
            onClose={() => setConnectOpen(false)}
            onConnected={(accountName) => {
              setConnectOpen(false)
              setFlash({ kind: 'success', text: `Connected "${accountName}".` })
              // Reload accounts, then switch the filter to the new one.
              metaFormsApi
                .listCtmAccounts()
                .then((data) => {
                  setAccounts(data)
                  const added = data.find(
                    (a) => !a.is_default && (a.name === accountName || a.ctm_account_id === accountName),
                  )
                  if (added) setSelectedAccountId(added.id)
                })
                .catch(() => {})
            }}
          />
        )}
      </main>
    </div>
  )
}

export default MetaCtmPage
