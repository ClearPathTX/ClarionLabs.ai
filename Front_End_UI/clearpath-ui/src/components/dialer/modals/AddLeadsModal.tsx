import {
  X,
  Upload,
  FileSpreadsheet,
  Database,
  Plus,
  RefreshCw,
} from 'lucide-react'

export type LeadSourceTab = 'manual' | 'sheets' | 'crm'

interface CrmLead {
  id: string
  name?: string
  phone_number: string
  custom_data?: Record<string, any> | null
}

interface AddLeadsModalProps {
  sourceTab: LeadSourceTab
  onSourceTabChange: (tab: LeadSourceTab) => void

  manualText: string
  onManualTextChange: (text: string) => void
  onAddManual: () => void | Promise<void>

  sheetsUrl: string
  onSheetsUrlChange: (url: string) => void
  sheetsLoading: boolean
  onImportSheets: () => void | Promise<void>

  crmFilter: string
  onCrmFilterChange: (val: string) => void
  crmLoading: boolean
  crmLeads: CrmLead[]
  selectedCrmLeadIds: Set<string>
  onSelectedCrmLeadsChange: (next: Set<string>) => void
  onLoadCrm: () => void | Promise<void>
  onAddCrmSelected: () => void | Promise<void>

  onClose: () => void
}

export const AddLeadsModal = ({
  sourceTab,
  onSourceTabChange,
  manualText,
  onManualTextChange,
  onAddManual,
  sheetsUrl,
  onSheetsUrlChange,
  sheetsLoading,
  onImportSheets,
  crmFilter,
  onCrmFilterChange,
  crmLoading,
  crmLeads,
  selectedCrmLeadIds,
  onSelectedCrmLeadsChange,
  onLoadCrm,
  onAddCrmSelected,
  onClose,
}: AddLeadsModalProps) => {
  const manualLineCount = manualText.trim().split('\n').filter(Boolean).length

  const formatPhone = (phone: string) => {
    const digits = phone.replace(/\D/g, '')
    if (digits.length === 11 && digits.startsWith('1')) {
      return `(${digits.slice(1, 4)}) ${digits.slice(4, 7)}-${digits.slice(7)}`
    }
    if (digits.length === 10) {
      return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`
    }
    return phone
  }

  return (
    <div
      className="dialer-modal-overlay"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="dialer-modal lg" onClick={(e) => e.stopPropagation()}>
        <div className="dialer-modal-head">
          <div className="dialer-modal-title">
            Add Leads
            <span className="dialer-modal-title-sub">
              Bulk-import phone numbers, paste from Sheets, or pick from CRM
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="dialer-modal-close"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        <div className="dialer-modal-tabs">
          <button
            type="button"
            onClick={() => onSourceTabChange('manual')}
            className={`dialer-modal-tab ${sourceTab === 'manual' ? 'active' : ''}`}
          >
            <Upload size={14} /> Manual Entry
          </button>
          <button
            type="button"
            onClick={() => onSourceTabChange('sheets')}
            className={`dialer-modal-tab ${sourceTab === 'sheets' ? 'active' : ''}`}
          >
            <FileSpreadsheet size={14} /> Google Sheets
          </button>
          <button
            type="button"
            onClick={() => {
              onSourceTabChange('crm')
              if (crmLeads.length === 0) onLoadCrm()
            }}
            className={`dialer-modal-tab ${sourceTab === 'crm' ? 'active' : ''}`}
          >
            <Database size={14} /> From CRM
          </button>
        </div>

        <div className="dialer-modal-body">
          {sourceTab === 'manual' && (
            <div className="flex flex-col gap-4">
              <p className="dialer-field-hint">
                Enter phone numbers, one per line. Optionally add name after a comma.
              </p>
              <textarea
                value={manualText}
                onChange={(e) => onManualTextChange(e.target.value)}
                placeholder={'2392706650, John Doe\n5551234567, Jane Smith\n8005551234'}
                rows={10}
                className="dialer-textarea dialer-input-mono"
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={onAddManual}
                  disabled={!manualText.trim()}
                  className="dialer-btn dialer-btn-primary dialer-btn-lg"
                >
                  <Plus size={16} />
                  Add {manualLineCount} Leads
                </button>
              </div>
            </div>
          )}

          {sourceTab === 'sheets' && (
            <div className="flex flex-col gap-4">
              <p className="dialer-field-hint">
                Paste a Google Sheets URL or Sheet ID. The sheet should have phone numbers
                in the first column and optional names in the second column.
              </p>
              <input
                type="text"
                value={sheetsUrl}
                onChange={(e) => onSheetsUrlChange(e.target.value)}
                placeholder="https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit"
                className="dialer-input"
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={onImportSheets}
                  disabled={!sheetsUrl.trim() || sheetsLoading}
                  className="dialer-btn dialer-btn-primary dialer-btn-lg"
                >
                  {sheetsLoading ? (
                    <>
                      <RefreshCw size={16} className="animate-spin" />
                      Importing...
                    </>
                  ) : (
                    <>
                      <FileSpreadsheet size={16} />
                      Import from Sheets
                    </>
                  )}
                </button>
              </div>
            </div>
          )}

          {sourceTab === 'crm' && (
            <div className="flex flex-col gap-4">
              <div className="flex items-center gap-3">
                <select
                  className="dialer-select"
                  style={{ maxWidth: 240 }}
                  value={crmFilter}
                  onChange={(e) => onCrmFilterChange(e.target.value)}
                >
                  <option value="all">All Leads</option>
                  <option value="new">New</option>
                  <option value="contacted">Contacted</option>
                  <option value="qualified">Qualified</option>
                </select>
                <button
                  type="button"
                  onClick={onLoadCrm}
                  disabled={crmLoading}
                  className="dialer-btn dialer-btn-secondary"
                >
                  {crmLoading ? 'Loading...' : 'Refresh'}
                </button>
              </div>

              {crmLeads.length === 0 ? (
                <div
                  className="text-center py-8"
                  style={{ color: 'var(--ink-mute)' }}
                >
                  {crmLoading ? 'Loading CRM leads...' : 'No leads found'}
                </div>
              ) : (
                <>
                  <div
                    className="flex flex-col gap-2 overflow-y-auto"
                    style={{ maxHeight: '320px' }}
                  >
                    {crmLeads.map((lead) => {
                      const selected = selectedCrmLeadIds.has(lead.id)
                      return (
                        <label
                          key={lead.id}
                          className={`dialer-row ${selected ? 'dialer-row-selected' : ''}`}
                        >
                          <input
                            type="checkbox"
                            className="dialer-checkbox"
                            checked={selected}
                            onChange={(e) => {
                              const newSet = new Set(selectedCrmLeadIds)
                              if (e.target.checked) newSet.add(lead.id)
                              else newSet.delete(lead.id)
                              onSelectedCrmLeadsChange(newSet)
                            }}
                          />
                          <div className="flex-1 min-w-0">
                            <div
                              className="font-medium truncate"
                              style={{ color: 'var(--ink)' }}
                            >
                              {lead.name || 'Unnamed'}
                            </div>
                            <div
                              className="text-sm font-mono truncate"
                              style={{ color: 'var(--ink-mute)' }}
                            >
                              {formatPhone(lead.phone_number)}
                            </div>
                          </div>
                          {lead.custom_data?.status && (
                            <span className="dialer-pill dialer-pill-mute">
                              {String(lead.custom_data.status)}
                            </span>
                          )}
                        </label>
                      )
                    })}
                  </div>
                  <div className="flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() => {
                        if (selectedCrmLeadIds.size === crmLeads.length) {
                          onSelectedCrmLeadsChange(new Set())
                        } else {
                          onSelectedCrmLeadsChange(new Set(crmLeads.map((l) => l.id)))
                        }
                      }}
                      className="dialer-btn dialer-btn-ghost dialer-btn-sm"
                    >
                      {selectedCrmLeadIds.size === crmLeads.length ? 'Deselect All' : 'Select All'}
                    </button>
                    <button
                      type="button"
                      onClick={onAddCrmSelected}
                      disabled={selectedCrmLeadIds.size === 0}
                      className="dialer-btn dialer-btn-primary"
                    >
                      <Plus size={16} />
                      Add {selectedCrmLeadIds.size} Leads
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
