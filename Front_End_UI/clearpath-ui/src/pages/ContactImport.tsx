import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  ArrowRight,
  Upload,
  CheckCircle2,
  FileText,
  AlertTriangle,
  HelpCircle,
} from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { contactApi } from '../services/crmApi'
import type { ImportSummary, NurtureStage, ImportMode } from '../services/crmApi'

const REQUIRED_FIELD = 'last_name'

const KNOWN_FIELDS: { key: string; label: string; required?: boolean }[] = [
  { key: 'last_name', label: 'Last Name', required: true },
  { key: 'first_name', label: 'First Name' },
  { key: 'middle_name', label: 'Middle Name' },
  { key: 'title', label: 'Title' },
  { key: 'department', label: 'Department' },
  { key: 'email', label: 'Email' },
  { key: 'phone', label: 'Phone' },
  { key: 'mobile', label: 'Mobile' },
  { key: 'gclid', label: 'GCLID' },
  { key: 'account_name', label: 'Account Name' },
  { key: 'mailing_city', label: 'City' },
  { key: 'mailing_state', label: 'State' },
  { key: 'mailing_zip', label: 'Zip' },
  { key: 'tags', label: 'Tags (semicolon-separated)' },
]

type Step = 1 | 2 | 3
type ObjectTab = 'standard' | 'custom'
type StandardObject = 'contacts'
type DataSource = 'csv'

const STANDARD_OBJECTS: { key: StandardObject; label: string; sub: string }[] = [
  { key: 'contacts', label: 'Accounts and Contacts', sub: 'Import nurture prospects + accounts' },
]

export const ContactImport = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()

  const [step, setStep] = useState<Step>(1)

  // Step 1 — three-panel choices
  const [objectTab, setObjectTab] = useState<ObjectTab>('standard')
  const [stdObject, setStdObject] = useState<StandardObject | null>('contacts')
  const [mode, setMode] = useState<ImportMode | null>(null)
  const [dataSource, setDataSource] = useState<DataSource | null>(null)

  // File picker (revealed once user picks "CSV")
  const [file, setFile] = useState<File | null>(null)
  const [headers, setHeaders] = useState<string[]>([])
  const [previewRows, setPreviewRows] = useState<string[][]>([])

  // Step 2 — mapping
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [source, setSource] = useState('import')
  const [nurtureStage, setNurtureStage] = useState<NurtureStage>('cold')

  // Step 3 — result
  const [importing, setImporting] = useState(false)
  const [summary, setSummary] = useState<ImportSummary | null>(null)
  const [error, setError] = useState<string | null>(null)

  const onFileChosen = async (f: File) => {
    setFile(f)
    setError(null)
    try {
      const text = await f.text()
      const lines = text.split(/\r?\n/).filter(Boolean).slice(0, 6)
      const parsed = lines.map((l) => parseCsvLine(l))
      const heads = parsed[0] || []
      setHeaders(heads)
      setPreviewRows(parsed.slice(1))

      // Auto-map by name match
      const auto: Record<string, string> = {}
      heads.forEach((h) => {
        const norm = h.toLowerCase().replace(/\s+/g, '_').trim()
        const match = KNOWN_FIELDS.find(
          (f) => f.key === norm || f.label.toLowerCase() === h.toLowerCase(),
        )
        if (match) auto[h] = match.key
      })
      setMapping(auto)
    } catch (e: any) {
      setError(e?.message || 'Could not read file')
    }
  }

  const mappedRequiredOk = useMemo(
    () => Object.values(mapping).includes(REQUIRED_FIELD),
    [mapping],
  )

  const step1Ready = !!stdObject && !!mode && !!dataSource && !!file && headers.length > 0

  const runImport = async () => {
    if (!file || !mode) return
    setImporting(true)
    setError(null)
    try {
      const transformed = await rewriteCsvWithMapping(file, mapping)
      const res = await contactApi.import(transformed, source, nurtureStage, mode)
      setSummary(res)
      setStep(3)
    } catch (e: any) {
      setError(e?.message || 'Import failed')
    } finally {
      setImporting(false)
    }
  }

  return (
    <CRMLayout
      breadcrumbs={[
        { label: 'Sales Hub', path: crmBase },
        { label: 'Contacts', path: `${crmBase}/contacts` },
        { label: 'Import' },
      ]}
    >
        {/* Stepper */}
        <div className="flex items-center justify-between bg-(--surface-2) border border-(--hairline-2) rounded-xl px-6 py-4">
          {[
            { n: 1 as Step, label: 'Choose data' },
            { n: 2 as Step, label: 'Edit mapping' },
            { n: 3 as Step, label: 'Start import' },
          ].map((s, idx) => (
            <div key={s.n} className="flex items-center gap-3 flex-1">
              <div
                className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-medium border ${
                  step >= s.n
                    ? 'bg-(--accent-soft) border-(--accent)/60 text-(--accent)'
                    : 'border-(--hairline-2) text-(--ink-soft)'
                }`}
              >
                {step > s.n ? <CheckCircle2 className="w-4 h-4" /> : s.n}
              </div>
              <div className={`text-sm ${step >= s.n ? 'text-(--ink)' : 'text-(--ink-mute)'}`}>
                {s.label}
              </div>
              {idx < 2 && <div className="flex-1 h-px bg-(--surface-3) mx-2" />}
            </div>
          ))}
        </div>

        {error && (
          <div className="flex items-start gap-2 p-3 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-sm text-(--accent-2)">
            <AlertTriangle className="w-4 h-4 mt-0.5" /> {error}
          </div>
        )}

        {step === 1 && (
          <Card>
            <h2 className="text-base font-semibold mb-1">Import your Data into ClarionLabs</h2>
            <p className="text-xs text-(--ink-soft) mb-5">
              You can import up to 50,000 records at a time.
            </p>

            {/* Three-panel layout matching screenshot 4 */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              {/* Panel 1: What kind of data */}
              <Panel
                title="What kind of data are you importing?"
                tip="Pick the object you want to load records into"
              >
                {/* tabs */}
                <div className="flex border-b border-(--hairline-2) mb-3 -mt-1">
                  {(['standard', 'custom'] as ObjectTab[]).map((t) => (
                    <button
                      key={t}
                      onClick={() => setObjectTab(t)}
                      className={`px-3 py-2 text-xs font-medium border-b-2 transition ${
                        objectTab === t
                          ? 'border-(--accent) text-(--accent)'
                          : 'border-transparent text-(--ink-soft) hover:text-(--ink)'
                      }`}
                    >
                      {t === 'standard' ? 'Standard objects' : 'Custom objects'}
                    </button>
                  ))}
                </div>
                {objectTab === 'standard' ? (
                  <div className="space-y-2">
                    {STANDARD_OBJECTS.map((o) => (
                      <PanelOption
                        key={o.key}
                        label={o.label}
                        sub={o.sub}
                        selected={stdObject === o.key}
                        onClick={() => setStdObject(o.key)}
                      />
                    ))}
                  </div>
                ) : (
                  <div className="text-xs text-(--ink-mute) py-3 px-1">
                    No custom objects yet. Define them in Setup → Object Manager.
                  </div>
                )}
              </Panel>

              {/* Panel 2: What do you want to do */}
              <Panel
                title="What do you want to do?"
                tip="Insert adds new rows. Update only modifies existing. Upsert does both."
                disabled={!stdObject}
              >
                <div className="space-y-2">
                  <PanelOption
                    label="Add new records"
                    sub="Skip duplicates (matched by email or phone)"
                    selected={mode === 'insert'}
                    onClick={() => setMode('insert')}
                  />
                  <PanelOption
                    label="Update existing records"
                    sub="Skip rows that don't match an existing contact"
                    selected={mode === 'update'}
                    onClick={() => setMode('update')}
                  />
                  <PanelOption
                    label="Add new and update existing"
                    sub="Upsert — create if new, otherwise update"
                    selected={mode === 'upsert'}
                    onClick={() => setMode('upsert')}
                  />
                </div>
              </Panel>

              {/* Panel 3: Where is your data */}
              <Panel
                title="Where is your data located?"
                tip="CSV is supported now. Outlook / Google sync coming soon."
                disabled={!mode}
              >
                <div className="space-y-2">
                  <PanelOption
                    label="CSV file"
                    sub="Upload a comma-separated file from your computer"
                    selected={dataSource === 'csv'}
                    onClick={() => setDataSource('csv')}
                  />
                  <PanelOption
                    label="Outlook contacts (coming soon)"
                    sub="Sync from Microsoft 365"
                    disabled
                  />
                  <PanelOption
                    label="Google contacts (coming soon)"
                    sub="Sync from Google Workspace"
                    disabled
                  />
                </div>
              </Panel>
            </div>

            {/* CSV picker reveals once dataSource = csv */}
            {dataSource === 'csv' && (
              <div className="mt-6 grid grid-cols-1 lg:grid-cols-3 gap-4">
                <div className="lg:col-span-2">
                  <label className="block border-2 border-dashed border-(--hairline-2) rounded-xl p-8 text-center cursor-pointer hover:border-(--accent-line) hover:bg-(--surface-2) transition">
                    <input
                      type="file"
                      accept=".csv,text/csv"
                      className="hidden"
                      onChange={(e) => e.target.files?.[0] && onFileChosen(e.target.files[0])}
                    />
                    <Upload className="w-7 h-7 text-(--accent) mx-auto mb-2" />
                    <div className="text-sm">
                      {file ? (
                        <span className="text-(--ink)">
                          <FileText className="inline w-4 h-4 mr-1 -mt-0.5" />
                          {file.name} ({(file.size / 1024).toFixed(1)} KB)
                        </span>
                      ) : (
                        <>
                          <span className="text-(--ink)">Click to choose a CSV file</span>
                          <div className="text-xs text-(--ink-mute) mt-1">or drag and drop</div>
                        </>
                      )}
                    </div>
                  </label>
                </div>
                <div className="space-y-3">
                  <Field label="Source label">
                    <input
                      className={inputCls}
                      value={source}
                      onChange={(e) => setSource(e.target.value)}
                    />
                  </Field>
                  <Field label="Initial nurture stage">
                    <select
                      className={inputCls}
                      value={nurtureStage}
                      onChange={(e) => setNurtureStage(e.target.value as NurtureStage)}
                    >
                      <option value="cold">Cold</option>
                      <option value="warm">Warm</option>
                      <option value="engaged">Engaged</option>
                      <option value="re_engagement">Re-engagement</option>
                    </select>
                  </Field>
                </div>
              </div>
            )}

            <div className="flex justify-between mt-8 pt-4 border-t border-(--hairline)">
              <button
                onClick={() => navigate(`${crmBase}/contacts`)}
                className="px-4 py-2 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3)"
              >
                Cancel
              </button>
              <button
                disabled={!step1Ready}
                onClick={() => setStep(2)}
                className="flex items-center gap-1.5 px-4 py-2 text-sm rounded-md border border-(--accent-line) bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft) disabled:opacity-40"
              >
                Next <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          </Card>
        )}

        {step === 2 && (
          <Card>
            <h2 className="text-base font-semibold mb-1">Map your columns</h2>
            <p className="text-xs text-(--ink-soft) mb-4">
              Match each column from your file to a contact field. Unmapped columns are ignored.
              {mode === 'update' && ' Mode: Update only (rows without a match are skipped).'}
              {mode === 'upsert' && ' Mode: Upsert (existing rows merged; new rows created).'}
              {mode === 'insert' && ' Mode: Insert only (duplicates skipped).'}
            </p>

            <div className="rounded-lg border border-(--hairline-2) overflow-x-auto">
              <table className="w-full text-sm min-w-[500px]">
                <thead className="bg-(--surface) text-xs uppercase tracking-wide text-(--ink-soft)">
                  <tr>
                    <th className="p-3 text-left">CSV column</th>
                    <th className="p-3 text-left">Sample</th>
                    <th className="p-3 text-left">Maps to</th>
                  </tr>
                </thead>
                <tbody>
                  {headers.map((h, i) => (
                    <tr key={h + i} className="border-t border-(--hairline)">
                      <td className="p-3 text-(--ink) font-medium">{h}</td>
                      <td className="p-3 text-(--ink-soft) truncate max-w-xs">
                        {previewRows[0]?.[i] || '—'}
                      </td>
                      <td className="p-3">
                        <select
                          value={mapping[h] || ''}
                          onChange={(e) =>
                            setMapping((m) => ({ ...m, [h]: e.target.value }))
                          }
                          className={inputCls}
                        >
                          <option value="">— Skip —</option>
                          {KNOWN_FIELDS.map((f) => (
                            <option key={f.key} value={f.key}>
                              {f.label}
                              {f.required ? ' *' : ''}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {!mappedRequiredOk && (
              <div className="mt-3 text-xs text-(--accent)">
                You must map at least one column to <code>Last Name</code>.
              </div>
            )}

            <div className="flex justify-between mt-6">
              <button
                onClick={() => setStep(1)}
                className="flex items-center gap-1.5 px-4 py-2 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3)"
              >
                <ArrowLeft className="w-4 h-4" /> Previous
              </button>
              <button
                disabled={!mappedRequiredOk || importing}
                onClick={runImport}
                className="flex items-center gap-1.5 px-4 py-2 text-sm rounded-md border border-(--accent-line) bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft) disabled:opacity-40"
              >
                {importing ? 'Importing…' : 'Start Import'} <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          </Card>
        )}

        {step === 3 && summary && (
          <Card>
            <div className="flex items-start gap-3">
              <CheckCircle2 className="w-6 h-6 text-(--ok) mt-0.5" />
              <div className="flex-1">
                <h2 className="text-base font-semibold">Import complete</h2>
                <p className="text-xs text-(--ink-soft) mt-1">
                  {summary.created} created • {summary.updated} updated •{' '}
                  {summary.skipped_duplicates} skipped • {summary.errors.length} error
                  {summary.errors.length === 1 ? '' : 's'}
                </p>
              </div>
            </div>

            {summary.errors.length > 0 && (
              <div className="mt-4 rounded-lg border border-(--accent-2-line) bg-(--accent-2-soft) p-3">
                <div className="text-xs font-medium text-(--accent-2) mb-2">Errors (first 50):</div>
                <ul className="text-xs text-(--accent-2) space-y-1 max-h-48 overflow-auto">
                  {summary.errors.map((e, i) => (
                    <li key={i}>• {e}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="flex justify-end gap-2 mt-6">
              <button
                onClick={() => {
                  setStep(1)
                  setFile(null)
                  setHeaders([])
                  setMapping({})
                  setSummary(null)
                  setMode(null)
                  setDataSource(null)
                }}
                className="px-4 py-2 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3)"
              >
                Import Another
              </button>
              <button
                onClick={() => navigate(`${crmBase}/contacts`)}
                className="px-4 py-2 text-sm rounded-md border border-(--accent-line) bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft)"
              >
                Go to Contacts
              </button>
            </div>
          </Card>
        )}
    </CRMLayout>
  )
}

const Card = ({ children }: { children: React.ReactNode }) => (
  <div className="rounded-xl border border-(--hairline-2) bg-(--surface-2) p-6">{children}</div>
)

const Panel = ({
  title,
  tip,
  disabled,
  children,
}: {
  title: string
  tip?: string
  disabled?: boolean
  children: React.ReactNode
}) => (
  <div
    className={`rounded-lg border border-(--hairline-2) bg-(--surface) p-3 ${
      disabled ? 'opacity-50 pointer-events-none' : ''
    }`}
  >
    <div className="flex items-start gap-1.5 mb-2">
      <div className="text-xs font-medium text-(--ink) flex-1">{title}</div>
      {tip && (
        <div title={tip}>
          <HelpCircle className="w-3.5 h-3.5 text-(--ink-mute)" />
        </div>
      )}
    </div>
    <div>{children}</div>
  </div>
)

const PanelOption = ({
  label,
  sub,
  selected,
  disabled,
  onClick,
}: {
  label: string
  sub?: string
  selected?: boolean
  disabled?: boolean
  onClick?: () => void
}) => (
  <button
    type="button"
    disabled={disabled}
    onClick={onClick}
    className={`w-full text-left px-3 py-2 rounded-md border text-xs transition ${
      selected
        ? 'border-(--accent)/60 bg-(--accent-soft) text-(--accent)'
        : 'border-(--hairline-2) text-(--ink) hover:border-(--hairline-2) hover:bg-(--surface-3)'
    } ${disabled ? 'opacity-50 cursor-not-allowed hover:bg-transparent' : ''}`}
  >
    <div className="font-medium">{label}</div>
    {sub && <div className="text-(--ink-mute) text-[11px] mt-0.5">{sub}</div>}
  </button>
)

const inputCls =
  'w-full px-3 py-1.5 rounded-md bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent)/50'

const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <label className="block text-xs">
    <span className="text-(--ink-soft)">{label}</span>
    <div className="mt-1">{children}</div>
  </label>
)

// Minimal CSV line parser handling quoted fields with commas.
function parseCsvLine(line: string): string[] {
  const out: string[] = []
  let cur = ''
  let inQ = false
  for (let i = 0; i < line.length; i++) {
    const ch = line[i]
    if (inQ) {
      if (ch === '"' && line[i + 1] === '"') {
        cur += '"'
        i++
      } else if (ch === '"') {
        inQ = false
      } else {
        cur += ch
      }
    } else {
      if (ch === ',') {
        out.push(cur)
        cur = ''
      } else if (ch === '"') {
        inQ = true
      } else {
        cur += ch
      }
    }
  }
  out.push(cur)
  return out
}

function escapeCsv(v: string): string {
  if (v == null) return ''
  if (v.includes(',') || v.includes('"') || v.includes('\n')) {
    return `"${v.replace(/"/g, '""')}"`
  }
  return v
}

async function rewriteCsvWithMapping(file: File, mapping: Record<string, string>): Promise<File> {
  const text = await file.text()
  const lines = text.split(/\r?\n/)
  if (!lines.length) return file
  const inHeaders = parseCsvLine(lines[0])

  const columnTargets: (string | null)[] = inHeaders.map((h) => mapping[h] || null)
  const outHeaders = columnTargets.filter((t): t is string => !!t)
  if (outHeaders.length === 0) return file

  const outLines = [outHeaders.join(',')]
  for (let i = 1; i < lines.length; i++) {
    const raw = lines[i]
    if (!raw.trim()) continue
    const cells = parseCsvLine(raw)
    const outRow = inHeaders
      .map((_, idx) => (columnTargets[idx] ? escapeCsv(cells[idx] ?? '') : null))
      .filter((c): c is string => c !== null)
    outLines.push(outRow.join(','))
  }

  const blob = new Blob([outLines.join('\n')], { type: 'text/csv' })
  return new File([blob], file.name.replace(/\.csv$/i, '') + '.mapped.csv', { type: 'text/csv' })
}

export default ContactImport
