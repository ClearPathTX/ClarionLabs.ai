import { useState } from 'react'
import { X, Check, AlertCircle, Loader2, Plug } from 'lucide-react'
import { Input } from '../../components/ui/Input'
import { metaFormsApi, type CtmAccountReactor } from '../../services/metaFormsApi'

interface Props {
  onClose: () => void
  onConnected: (accountName: string) => void
}

// Brand-token buttons matching the Meta→CTM module's --accent (teal) language,
// rather than the global Button component's blue gradient.
const PRIMARY_BTN =
  'inline-flex items-center justify-center gap-1.5 min-w-[7rem] px-4 py-2 rounded-xl text-sm font-medium ' +
  'bg-(--accent) text-(--accent-ink) hover:brightness-110 active:scale-[0.98] transition ' +
  'disabled:opacity-50 disabled:cursor-not-allowed disabled:active:scale-100'
const GHOST_BTN =
  'inline-flex items-center justify-center px-4 py-2 rounded-xl text-sm font-medium ' +
  'text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-2) transition ' +
  'disabled:opacity-50 disabled:cursor-not-allowed'

type Step = 'credentials' | 'reactors'

/**
 * Two-step "Connect a CTM account" flow:
 *   1. Enter access/secret keys → validate. The CTM account id is DERIVED from
 *      the keys (CTM /accounts.json) — the user never types it.
 *   2. Multi-select which form reactors to sync → save (keys stored encrypted).
 *
 * The default Clearpath account is env-backed and is NOT created here — this
 * modal only adds additional connected accounts.
 */
export const ConnectCtmAccountModal = ({ onClose, onConnected }: Props) => {
  const [step, setStep] = useState<Step>('credentials')
  const [name, setName] = useState('')
  const [accessKey, setAccessKey] = useState('')
  const [secretKey, setSecretKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Derived from the keys on validate.
  const [ctmAccountId, setCtmAccountId] = useState<string | null>(null)
  const [reactors, setReactors] = useState<CtmAccountReactor[]>([])
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [reactorSearch, setReactorSearch] = useState('')

  const handleValidate = async () => {
    setError(null)
    if (!accessKey.trim() || !secretKey.trim()) {
      setError('Access key and secret key are both required.')
      return
    }
    setBusy(true)
    try {
      const resp = await metaFormsApi.validateCtmAccount({
        access_key: accessKey.trim(),
        secret_key: secretKey.trim(),
      })
      if (resp.accounts.length > 1) {
        // Rare: keys span multiple CTM accounts. Keep it simple for v1 —
        // surface the ids so the user knows to use a single-account key.
        setError(
          `These keys access ${resp.accounts.length} CTM accounts ` +
            `(${resp.accounts.map((a) => a.ctm_account_id).join(', ')}). ` +
            'Use a key scoped to a single account.',
        )
        return
      }
      setCtmAccountId(resp.ctm_account_id ?? null)
      setReactors(resp.reactors)
      // Pre-select nothing — the user explicitly picks what to sync.
      setSelected(new Set())
      setStep('reactors')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not validate those keys.')
    } finally {
      setBusy(false)
    }
  }

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleSave = async () => {
    setError(null)
    setBusy(true)
    try {
      const account = await metaFormsApi.createCtmAccount({
        name: name.trim() || undefined,
        access_key: accessKey.trim(),
        secret_key: secretKey.trim(),
        ctm_account_id: ctmAccountId ?? undefined,
        selected_ctm_reactor_ids: Array.from(selected),
      })
      onConnected(account.name || account.ctm_account_id)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to connect the account.')
    } finally {
      setBusy(false)
    }
  }

  const filteredReactors =
    reactorSearch.trim() === ''
      ? reactors
      : reactors.filter((r) => {
          const q = reactorSearch.trim().toLowerCase()
          return (
            (r.name || '').toLowerCase().includes(q) ||
            r.ctm_reactor_id.toLowerCase().includes(q) ||
            (r.tracking_source || '').toLowerCase().includes(q)
          )
        })

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="bg-(--surface) border border-(--hairline) rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col shadow-xl">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-(--hairline)">
          <div className="flex items-center gap-2">
            <Plug className="w-5 h-5 text-(--accent)" />
            <h2 className="text-lg font-semibold text-(--ink)">Connect a CTM account</h2>
          </div>
          <button onClick={onClose} className="text-(--ink-mute) hover:text-(--ink)">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="px-6 py-5 overflow-y-auto">
          {error && (
            <div className="mb-4 p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) flex items-center gap-2 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0" />
              {error}
            </div>
          )}

          {step === 'credentials' && (
            <div className="space-y-4">
              <p className="text-sm text-(--ink-mute)">
                Enter the access and secret key for the CTM account you want to add.
                We look up the account from the keys, validate them against CTM,
                then store them encrypted.
              </p>
              <div>
                <label className="block text-sm text-(--ink) mb-1">Display name (optional)</label>
                <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Acme Recovery" />
              </div>
              <div>
                <label className="block text-sm text-(--ink) mb-1">Access key</label>
                <Input value={accessKey} onChange={(e) => setAccessKey(e.target.value)} />
              </div>
              <div>
                <label className="block text-sm text-(--ink) mb-1">Secret key</label>
                <Input
                  type="password"
                  value={secretKey}
                  onChange={(e) => setSecretKey(e.target.value)}
                />
              </div>
            </div>
          )}

          {step === 'reactors' && (
            <div className="space-y-3">
              <p className="text-sm text-(--ink-mute)">
                Keys validated. Pick which form reactors to sync from this account —
                only the ones you select will appear in the module.
              </p>
              <Input
                value={reactorSearch}
                onChange={(e) => setReactorSearch(e.target.value)}
                placeholder="Search reactors…"
              />
              <div className="border border-(--hairline) rounded-xl divide-y divide-(--hairline) max-h-[40vh] overflow-y-auto">
                {filteredReactors.length === 0 && (
                  <div className="p-4 text-sm text-(--ink-mute) text-center">
                    {reactors.length === 0
                      ? 'No form reactors found on this account.'
                      : 'No reactors match your search.'}
                  </div>
                )}
                {filteredReactors.map((r) => {
                  const isSel = selected.has(r.ctm_reactor_id)
                  return (
                    <button
                      key={r.ctm_reactor_id}
                      onClick={() => toggle(r.ctm_reactor_id)}
                      className="w-full flex items-center gap-3 px-4 py-3 text-left hover:bg-(--canvas) transition-colors"
                    >
                      <span
                        className={`w-5 h-5 rounded-md border flex items-center justify-center shrink-0 ${
                          isSel ? 'bg-(--accent) border-(--accent)' : 'border-(--hairline)'
                        }`}
                      >
                        {isSel && <Check className="w-3.5 h-3.5 text-white" />}
                      </span>
                      <span className="min-w-0">
                        <span className="block text-sm text-(--ink) truncate">
                          {r.name || r.ctm_reactor_id}
                        </span>
                        <span className="block text-xs text-(--ink-mute) truncate">
                          {r.ctm_reactor_id}
                          {r.tracking_source ? ` · ${r.tracking_source}` : ''}
                          {r.receiver_url ? '' : ' · no URL'}
                        </span>
                      </span>
                    </button>
                  )
                })}
              </div>
              <p className="text-xs text-(--ink-mute)">{selected.size} selected</p>
            </div>
          )}
        </div>

        {/* Footer — uses the module's --accent brand tokens, not the global
            blue Button component. */}
        <div className="flex items-center justify-end gap-2 px-6 py-4 border-t border-(--hairline)">
          <button onClick={onClose} disabled={busy} className={GHOST_BTN}>
            Cancel
          </button>
          {step === 'credentials' && (
            <button onClick={handleValidate} disabled={busy} className={PRIMARY_BTN}>
              {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Validate keys'}
            </button>
          )}
          {step === 'reactors' && (
            <>
              <button onClick={() => setStep('credentials')} disabled={busy} className={GHOST_BTN}>
                Back
              </button>
              <button
                onClick={handleSave}
                disabled={busy || selected.size === 0}
                className={PRIMARY_BTN}
              >
                {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : `Connect (${selected.size})`}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export default ConnectCtmAccountModal
