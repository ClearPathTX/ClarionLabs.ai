import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Save,
  Trash2,
  RotateCcw,
  ArrowRightCircle,
  User as UserIcon,
  Building2,
  MapPin,
  Calendar,
  Tag as TagIcon,
  Plus,
  X,
  ArrowUpRight,
  ArrowDownLeft,
} from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { contactApi, crmApi } from '../services/crmApi'
import type { ContactDetail as TContactDetail, NurtureStage, CRMAccount, TeamMember, ReferralActivityResponse, LinkedProspectItem } from '../services/crmApi'

const STAGE_LABEL: Record<NurtureStage, string> = {
  cold: 'Cold',
  warm: 'Warm',
  engaged: 'Engaged',
  re_engagement: 'Re-engagement',
  do_not_contact: 'Do Not Contact',
}

const formatDateTime = (v: string | null) => {
  if (!v) return '—'
  const d = new Date(v)
  return d.toLocaleString(undefined, {
    month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit',
  })
}

export const ContactDetail = () => {
  const { contactId } = useParams<{ contactId: string }>()
  const navigate = useNavigate()
  const crmBase = getCrmBase()

  const [contact, setContact] = useState<TContactDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [dirty, setDirty] = useState<Partial<TContactDetail>>({})
  const [error, setError] = useState<string | null>(null)
  const [converting, setConverting] = useState(false)
  const [newTag, setNewTag] = useState('')
  const [accounts, setAccounts] = useState<CRMAccount[]>([])
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [allContacts, setAllContacts] = useState<Array<{ id: string; full_name: string }>>([])
  const [referralActivity, setReferralActivity] = useState<ReferralActivityResponse | null>(null)
  const [linkedProspects, setLinkedProspects] = useState<LinkedProspectItem[]>([])

  const load = async () => {
    if (!contactId) return
    setLoading(true)
    try {
      const [c, accts, team, contacts, refActivity, linked] = await Promise.all([
        contactApi.get(contactId),
        contactApi.listAccounts().catch(() => [] as CRMAccount[]),
        crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
        contactApi.list({ page_size: 200 }).then((r) => (r as any).contacts?.map((ct: any) => ({ id: ct.id, full_name: ct.full_name })) || []).catch(() => []),
        contactApi.getReferralActivity(contactId).catch(() => null),
        contactApi.getLinkedProspects(contactId).catch(() => ({ linked_prospects: [], total: 0 })),
      ])
      setContact(c)
      setAccounts(accts)
      setTeamMembers(team)
      setAllContacts(contacts)
      setReferralActivity(refActivity)
      setLinkedProspects(linked.linked_prospects || [])
      setDirty({})
    } catch (e: any) {
      setError(e?.message || 'Failed to load contact')
    } finally {
      setLoading(false)
    }
  }

  const resolveUserName = (userId: number | null | undefined): string => {
    if (!userId) return '—'
    const m = teamMembers.find((t) => t.user_id === userId)
    if (!m) return `User #${userId}`
    return [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
  }

  useEffect(() => {
    load()
  }, [contactId])

  const addTag = () => {
    if (!newTag.trim() || !contact) return
    const tag = newTag.trim()
    const currentTags = contact.tags || []
    if (currentTags.includes(tag)) { setNewTag(''); return }
    const updatedTags = [...currentTags, tag]
    setField('tags', updatedTags)
    setNewTag('')
  }

  const removeTag = (tag: string) => {
    if (!contact) return
    const updatedTags = (contact.tags || []).filter((t) => t !== tag)
    setField('tags', updatedTags)
  }

  const setField = (k: keyof TContactDetail, v: any) => {
    setDirty((d) => ({ ...d, [k]: v }))
    setContact((c) => (c ? { ...c, [k]: v } : c))
  }

  const save = async () => {
    if (!contactId || Object.keys(dirty).length === 0) return
    setSaving(true)
    setError(null)
    try {
      const updated = await contactApi.update(contactId, dirty as any)
      setContact(updated)
      setDirty({})
    } catch (e: any) {
      setError(e?.message || 'Failed to save')
    } finally {
      setSaving(false)
    }
  }

  const convert = async () => {
    if (!contactId) return
    if (!confirm('Promote this contact to an active prospect in the pipeline?')) return
    setConverting(true)
    try {
      const res = await contactApi.convertToLead(contactId)
      navigate(`${crmBase}/prospects/${res.lead_id}`)
    } catch (e: any) {
      setError(e?.message || 'Failed to convert')
    } finally {
      setConverting(false)
    }
  }

  const remove = async () => {
    if (!contactId || !contact) return
    if (contact.is_deleted) {
      await contactApi.restore(contactId)
    } else {
      if (!confirm('Soft-delete this contact?')) return
      await contactApi.delete(contactId)
    }
    load()
  }

  const breadcrumbs = [
    { label: 'Sales Hub', path: crmBase },
    { label: 'Contacts', path: `${crmBase}/contacts` },
    { label: contact?.full_name || 'Contact' },
  ]

  const headerActions = contact ? (
    <div className="flex items-center gap-2">
      {contact.converted_to_lead_id ? (
        <button
          onClick={() => navigate(`${crmBase}/leads/${contact.converted_to_lead_id}`)}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--ok-line) bg-(--ok-soft) text-(--ok) hover:bg-(--ok-soft)"
        >
          Open Prospect #{contact.converted_to_lead_id}
        </button>
      ) : (
        <button
          onClick={convert}
          disabled={converting || contact.is_deleted}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--accent-line) bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft) disabled:opacity-50"
        >
          <ArrowRightCircle className="w-4 h-4" />
          {converting ? 'Converting...' : 'Convert to Prospect'}
        </button>
      )}
      <button
        onClick={save}
        disabled={saving || Object.keys(dirty).length === 0}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--accent-line) bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft) disabled:opacity-50"
      >
        <Save className="w-4 h-4" /> {saving ? 'Saving...' : 'Save'}
      </button>
      <button
        onClick={remove}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3)"
      >
        {contact.is_deleted ? (
          <>
            <RotateCcw className="w-4 h-4" /> Restore
          </>
        ) : (
          <>
            <Trash2 className="w-4 h-4" /> Delete
          </>
        )}
      </button>
    </div>
  ) : undefined

  return (
    <CRMLayout
      breadcrumbs={breadcrumbs}
      headerActions={headerActions}
      loading={loading}
      loadingMessage="Loading contact..."
    >
      {!contact ? (
        <div className="flex items-center justify-center py-20 text-(--ink-soft)">
          Contact not found
        </div>
      ) : (
        <>
      {error && (
        <div className="max-w-6xl mx-auto px-6 mt-4 text-sm text-(--accent-2)">{error}</div>
      )}

      <div className="max-w-6xl mx-auto px-6 py-6 grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Left + middle: contact info */}
        <div className="lg:col-span-2 space-y-5">
          <Section icon={<UserIcon className="w-4 h-4" />} title="Contact Information">
            <Grid>
              <Editable label="Salutation" value={contact.salutation} onChange={(v) => setField('salutation', v)} />
              <Editable label="First Name" value={contact.first_name} onChange={(v) => setField('first_name', v)} />
              <Editable label="Middle Name" value={contact.middle_name} onChange={(v) => setField('middle_name', v)} />
              <Editable label="Last Name" value={contact.last_name} onChange={(v) => setField('last_name', v)} />
              <Editable label="Suffix" value={contact.suffix} onChange={(v) => setField('suffix', v)} />
              <Editable label="Title" value={contact.title} onChange={(v) => setField('title', v)} />
              <Editable label="Department" value={contact.department} onChange={(v) => setField('department', v)} />
              <Editable label="Email" value={contact.email} onChange={(v) => setField('email', v)} />
              <Editable label="Phone" value={contact.phone} onChange={(v) => setField('phone', v)} />
              <Editable label="Mobile" value={contact.mobile} onChange={(v) => setField('mobile', v)} />
              <Editable label="Fax" value={contact.fax} onChange={(v) => setField('fax', v)} />
              <Editable label="GCLID" value={contact.gclid} onChange={(v) => setField('gclid', v)} />
              <SelectField
                label="Reports To"
                value={contact.reports_to_contact_id || ''}
                options={[
                  { value: '', label: '— None —' },
                  ...allContacts.filter((c) => c.id !== contactId).map((c) => ({ value: c.id, label: c.full_name })),
                ]}
                onChange={(v) => setField('reports_to_contact_id', v || null)}
              />
            </Grid>
          </Section>

          <Section icon={<MapPin className="w-4 h-4" />} title="Mailing Address">
            <Grid>
              <Editable label="Street" value={contact.mailing_street} onChange={(v) => setField('mailing_street', v)} />
              <Editable label="City" value={contact.mailing_city} onChange={(v) => setField('mailing_city', v)} />
              <Editable label="State" value={contact.mailing_state} onChange={(v) => setField('mailing_state', v)} />
              <Editable label="Zip" value={contact.mailing_zip} onChange={(v) => setField('mailing_zip', v)} />
              <Editable label="Country" value={contact.mailing_country} onChange={(v) => setField('mailing_country', v)} />
            </Grid>
          </Section>

          <Section icon={<Building2 className="w-4 h-4" />} title="Nurture & Account">
            <Grid>
              <SelectField
                label="Nurture Stage"
                value={contact.nurture_stage}
                options={(Object.keys(STAGE_LABEL) as NurtureStage[]).map((s) => ({ value: s, label: STAGE_LABEL[s] }))}
                onChange={(v) => setField('nurture_stage', v)}
              />
              <Editable label="Source" value={contact.source} onChange={(v) => setField('source', v)} />
              <SelectField
                label="Account"
                value={contact.account_id || ''}
                options={[
                  { value: '', label: '— None —' },
                  ...accounts.map((a) => ({ value: a.id, label: a.name })),
                ]}
                onChange={(v) => setField('account_id', v || null)}
              />
              <ReadField label="Activity Count" value={String(contact.activity_count)} />
              <ReadField label="Last Activity" value={formatDateTime(contact.last_activity_at)} />
              <Editable
                label="Next Activity"
                value={contact.next_activity_at?.slice(0, 16) ?? ''}
                onChange={(v) => setField('next_activity_at', v ? new Date(v).toISOString() : null)}
                inputType="datetime-local"
              />
            </Grid>
          </Section>

          <Section icon={<TagIcon className="w-4 h-4" />} title="Description">
            <textarea
              rows={4}
              value={contact.description || ''}
              onChange={(e) => setField('description', e.target.value)}
              className="w-full px-3 py-2 rounded-md bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent)/50"
              placeholder="Notes about this contact, relationship history, conversation context…"
            />
          </Section>
        </div>

        {/* Right column: tags + meta + activity */}
        <div className="space-y-5">
          <Section icon={<TagIcon className="w-4 h-4" />} title="Tags">
            <div className="flex flex-wrap gap-1.5 mb-3">
              {(contact.tags || []).length === 0 && !newTag && (
                <span className="text-xs text-(--ink-mute)">No tags yet.</span>
              )}
              {(contact.tags || []).map((t) => (
                <span
                  key={t}
                  className="text-xs px-2 py-0.5 rounded-full border border-(--accent-line) bg-(--accent-soft) text-(--accent) flex items-center gap-1 group"
                >
                  {t}
                  <button
                    onClick={() => removeTag(t)}
                    className="opacity-0 group-hover:opacity-100 text-(--accent) hover:text-(--accent-2) transition-opacity"
                    title="Remove tag"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <input
                value={newTag}
                onChange={(e) => setNewTag(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && addTag()}
                placeholder="Add tag..."
                maxLength={40}
                className="flex-1 px-2.5 py-1.5 rounded-md bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent)/50"
              />
              <button
                onClick={addTag}
                disabled={!newTag.trim()}
                className="p-1.5 rounded-md bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent-soft) disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Plus className="w-4 h-4" />
              </button>
            </div>
          </Section>

          <Section icon={<Calendar className="w-4 h-4" />} title="System">
            <div className="space-y-2 text-xs text-(--ink-soft)">
              <div className="flex justify-between">
                <span>Created</span>
                <span className="text-(--ink)">{formatDateTime(contact.created_at)}</span>
              </div>
              <div className="flex justify-between">
                <span>Updated</span>
                <span className="text-(--ink)">{formatDateTime(contact.updated_at)}</span>
              </div>
              <div className="flex justify-between">
                <span>Owner</span>
                <span className="text-(--ink)">
                  {resolveUserName(contact.owner_user_id)}
                </span>
              </div>
              {contact.converted_at && (
                <div className="flex justify-between">
                  <span>Converted</span>
                  <span className="text-(--ink)">{formatDateTime(contact.converted_at)}</span>
                </div>
              )}
            </div>
          </Section>

          {/* Referral Activity */}
          {referralActivity && (referralActivity.referred_out_count > 0 || referralActivity.referred_in_count > 0) && (
            <Section icon={<ArrowUpRight className="w-4 h-4" />} title="Referral Activity">
              <div className="space-y-3">
                <div className="flex gap-4 text-xs">
                  <div className="flex items-center gap-1.5">
                    <ArrowUpRight className="w-3.5 h-3.5 text-(--accent)" />
                    <span className="text-(--ink-soft)">Referred Out:</span>
                    <span className="text-(--ink) font-semibold">{referralActivity.referred_out_count}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <ArrowDownLeft className="w-3.5 h-3.5 text-(--ok)" />
                    <span className="text-(--ink-soft)">Referred In:</span>
                    <span className="text-(--ink) font-semibold">{referralActivity.referred_in_count}</span>
                  </div>
                </div>
                {referralActivity.leads.length > 0 && (
                  <ul className="space-y-1.5 max-h-[160px] overflow-y-auto">
                    {referralActivity.leads.map(lead => (
                      <li
                        key={`${lead.direction}-${lead.lead_id}`}
                        onClick={() => navigate(`${crmBase}/prospects/${lead.lead_id}`)}
                        className="px-2.5 py-2 rounded-md bg-(--surface) border border-(--hairline) text-xs flex items-center gap-2 cursor-pointer hover:bg-(--surface-3)"
                      >
                        {lead.direction === 'out'
                          ? <ArrowUpRight className="w-3 h-3 text-(--accent) shrink-0" />
                          : <ArrowDownLeft className="w-3 h-3 text-(--ok) shrink-0" />
                        }
                        <span className="text-(--ink) font-medium truncate flex-1">{lead.lead_name || `Prospect #${lead.lead_id}`}</span>
                        {lead.date && (
                          <span className="text-[10px] text-(--ink-mute) shrink-0">{new Date(lead.date).toLocaleDateString()}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </Section>
          )}

          {/* Linked Prospects */}
          {linkedProspects.filter(lp => lp.lead_id > 0).length > 0 && (
            <Section icon={<ArrowRightCircle className="w-4 h-4" />} title={`Linked Prospects (${linkedProspects.filter(lp => lp.lead_id > 0).length})`}>
              <ul className="space-y-1.5">
                {linkedProspects.filter(lp => lp.lead_id > 0).map(lp => (
                  <li
                    key={lp.role_id}
                    onClick={() => navigate(`${crmBase}/prospects/${lp.lead_id}`)}
                    className="px-2.5 py-2 rounded-md bg-(--surface) border border-(--hairline) text-xs flex items-center gap-2 cursor-pointer hover:bg-(--surface-3)"
                  >
                    <div className="w-7 h-7 rounded-full bg-pink-500/10 flex items-center justify-center text-[10px] font-bold text-pink-400 shrink-0">
                      {(lp.lead_name || '??').slice(0, 2).toUpperCase()}
                    </div>
                    <div className="flex-1 min-w-0">
                      <span className="text-(--ink) font-medium truncate block">{lp.lead_name || `Prospect #${lp.lead_id}`}</span>
                      <div className="flex items-center gap-1.5 text-[10px] text-(--ink-mute)">
                        <span className="capitalize px-1.5 py-0.5 rounded bg-pink-500/10 text-pink-400 font-medium">{(lp.relationship_type || 'other').replace(/_/g, ' ')}</span>
                        {lp.is_primary && <span className="px-1.5 py-0.5 rounded bg-(--accent-soft) text-(--accent) font-semibold">Primary</span>}
                        {lp.lead_status && <><span className="w-[3px] h-[3px] rounded-full bg-(--ink-mute)" /><span className="capitalize">{lp.lead_status.replace(/_/g, ' ')}</span></>}
                        {lp.lead_facility && <><span className="w-[3px] h-[3px] rounded-full bg-(--ink-mute)" /><span>{lp.lead_facility}</span></>}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </div>
      </div>
        </>
      )}
    </CRMLayout>
  )
}

const Section = ({
  icon,
  title,
  children,
}: {
  icon: React.ReactNode
  title: string
  children: React.ReactNode
}) => (
  <div className="rounded-xl border border-(--hairline-2) bg-(--surface-2) overflow-hidden">
    <div className="px-4 py-2.5 border-b border-(--hairline-2) flex items-center gap-2 text-sm font-medium text-(--ink)">
      <span className="text-(--accent)">{icon}</span> {title}
    </div>
    <div className="p-4">{children}</div>
  </div>
)

const Grid = ({ children }: { children: React.ReactNode }) => (
  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">{children}</div>
)

const inputCls =
  'w-full px-2.5 py-1.5 rounded-md bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent)/50 disabled:opacity-60'

const Editable = ({
  label,
  value,
  onChange,
  inputType = 'text',
  disabled,
}: {
  label: string
  value: string | null | undefined
  onChange: (v: string) => void
  inputType?: string
  disabled?: boolean
}) => (
  <label className="block text-xs">
    <span className="text-(--ink-soft)">{label}</span>
    <input
      type={inputType}
      disabled={disabled}
      value={value ?? ''}
      onChange={(e) => onChange(e.target.value)}
      className={inputCls + ' mt-1'}
    />
  </label>
)

const ReadField = ({ label, value }: { label: string; value: string }) => (
  <div className="text-xs">
    <div className="text-(--ink-soft)">{label}</div>
    <div className="mt-1 px-2.5 py-1.5 rounded-md bg-(--surface) border border-(--hairline) text-sm text-(--ink)">
      {value}
    </div>
  </div>
)

const SelectField = ({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: string
  options: { value: string; label: string }[]
  onChange: (v: string) => void
}) => (
  <label className="block text-xs">
    <span className="text-(--ink-soft)">{label}</span>
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={inputCls + ' mt-1'}
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  </label>
)

export default ContactDetail
