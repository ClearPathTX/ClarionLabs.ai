import { useState } from 'react'
import { Icon } from '../Icon'
import { FieldCombobox } from './FieldCombobox'
import { Tooltip } from './Tooltip'
import type { UseSalesforceMappingDataResult } from './useSalesforceMappingData'

interface Props {
  data: UseSalesforceMappingDataResult
}

export function FieldMappingBody({ data }: Props) {
  const [showOptional, setShowOptional] = useState(false)
  const [autoMsg, setAutoMsg] = useState<string | null>(null)
  if (!data.fieldsData) return null

  const requiredConcepts = data.requiredConcepts
  const optionalConcepts = data.optionalConcepts
  const optionalMapped = optionalConcepts.filter((c) => data.fieldMappings[c.key]).length

  const allConcepts = [...requiredConcepts, ...optionalConcepts]
  const autoSuggestable = allConcepts.filter((c) => {
    const auto = data.getAutoDetectedInfo(c.key)
    if (!auto) return false
    const current = data.fieldMappings[c.key]
    return !current || String(current) !== String(auto.field_id)
  })

  const applyAutoSuggestAll = () => {
    let applied = 0
    for (const c of allConcepts) {
      const auto = data.getAutoDetectedInfo(c.key)
      if (!auto) continue
      const current = data.fieldMappings[c.key]
      if (current && String(current) === String(auto.field_id)) continue
      data.setFieldMapping(c.key, String(auto.field_id))
      applied += 1
    }
    setAutoMsg(`Auto-suggested ${applied} ${applied === 1 ? 'field' : 'fields'}. Review and save when ready.`)
    setTimeout(() => setAutoMsg(null), 4000)
  }

  return (
    <>
      <div className="fm-toolbar">
        <div className="fm-toolbar-meta">
          {autoSuggestable.length > 0 ? (
            <>
              <Icon name="sparkle" size={13} />
              <span>
                <b>{autoSuggestable.length}</b> {autoSuggestable.length === 1 ? 'field has' : 'fields have'} an auto-suggested match
              </span>
            </>
          ) : (
            <>
              <Icon name="check" size={13} />
              <span>No auto-suggestions pending — every detected match is already applied.</span>
            </>
          )}
        </div>
        <Tooltip
          content="Auto-detects best-match Salesforce fields for every unmapped concept based on naming + type heuristics. Review before saving."
          side="bottom"
          align="end"
        >
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={applyAutoSuggestAll}
            disabled={autoSuggestable.length === 0}
          >
            <Icon name="sparkle" size={13} />
            Auto-suggest all
          </button>
        </Tooltip>
      </div>

      {autoMsg && (
        <div className="msg success" role="status" style={{ marginBottom: 12 }}>
          <Icon name="check" size={14} /> {autoMsg}
        </div>
      )}

      <div className="fm-table">
        <div className="fm-cell-head">Clarion concept</div>
        <div className="fm-cell-head r">Salesforce field</div>
        {requiredConcepts.map((concept) => (
          <FieldRow key={concept.key} concept={concept} data={data} />
        ))}
        {showOptional && optionalConcepts.map((concept) => (
          <FieldRow key={concept.key} concept={concept} data={data} />
        ))}
      </div>

      {optionalConcepts.length > 0 && (
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            marginTop: 18,
            padding: '14px 16px',
            background: 'var(--surface-2)',
            border: '1px dashed var(--divider)',
            borderRadius: 'var(--r-md)',
          }}
        >
          <div
            style={{
              fontFamily: 'var(--f-mono)',
              fontSize: 11,
              letterSpacing: '0.16em',
              textTransform: 'uppercase',
              color: 'var(--ink-mute)',
              fontWeight: 700,
            }}
          >
            ● Optional fields · {optionalMapped} / {optionalConcepts.length} mapped — Enhance data quality
          </div>
          <button className="btn btn-secondary btn-sm" onClick={() => setShowOptional((v) => !v)}>
            {showOptional ? 'Hide optional' : 'Show optional'}
            <Icon name="chevron" size={12} />
          </button>
        </div>
      )}
    </>
  )
}

interface RowProps {
  concept: UseSalesforceMappingDataResult['requiredConcepts'][number]
  data: UseSalesforceMappingDataResult
}

function FieldRow({ concept, data }: RowProps) {
  const fieldId = data.fieldMappings[concept.key] || ''
  const opts = data.getFieldOptionsForConcept(concept)
  const auto = data.getAutoDetectedInfo(concept.key)
  const autoSelected = !!(auto && String(auto.field_id) === fieldId)

  return (
    <div className="fm-row">
      <div className="fm-row-l">
        <div className="fm-concept">
          {concept.label}
          {concept.required && (
            <Tooltip content="Required for attribution + funnel reporting. Leaving this unmapped means the corresponding analytics will be silently zero.">
              <span className="fm-required-tag">Required</span>
            </Tooltip>
          )}
          {auto && (
            <Tooltip content="Clarion auto-detected this match from your Salesforce schema. Verify and accept it, or pick a different field.">
              <span className="fm-required-tag" style={{ color: 'var(--accent)' }}>Auto</span>
            </Tooltip>
          )}
        </div>
        <div className="fm-concept-desc">{concept.description}</div>
      </div>
      <div className="fm-row-r">
        <FieldCombobox
          value={fieldId}
          options={opts}
          conceptRequired={concept.required}
          onChange={(next) => data.setFieldMapping(concept.key, next)}
          ariaLabel={`Map ${concept.label} to Salesforce field`}
          autoDetected={autoSelected}
        />
      </div>
    </div>
  )
}
