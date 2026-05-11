import { useState } from 'react'
import { Icon } from '../Icon'
import type { UseSalesforceMappingDataResult } from './useSalesforceMappingData'

interface Props {
  data: UseSalesforceMappingDataResult
}

export function FieldMappingBody({ data }: Props) {
  const [showOptional, setShowOptional] = useState(false)
  if (!data.fieldsData) return null

  const requiredConcepts = data.requiredConcepts
  const optionalConcepts = data.optionalConcepts
  const optionalMapped = optionalConcepts.filter((c) => data.fieldMappings[c.key]).length

  return (
    <>
      <div className="fm-table">
        <div className="fm-cell-head">Clarion concept</div>
        <div className="fm-cell-head c">Wire</div>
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
  const selected = opts.find((f) => String(f.id) === fieldId)
  const isCustom = !!selected?.is_custom
  const isUnmapped = !selected
  const auto = data.getAutoDetectedInfo(concept.key)

  return (
    <div className="fm-row">
      <div className="fm-row-l">
        <div className="fm-concept">
          {concept.label}
          {concept.required && <span className="fm-required-tag">Required</span>}
          {auto && <span className="fm-required-tag" style={{ color: 'var(--accent)' }}>Auto</span>}
        </div>
        <div className="fm-concept-desc">{concept.description}</div>
      </div>
      <div className="fm-row-w">
        <div className="fm-wire">
          <span className="fm-wire-dot-l" />
          <span className="fm-wire-dot-r" />
        </div>
      </div>
      <div className="fm-row-r">
        <select
          className={`fm-select${isCustom ? ' custom' : ''}${isUnmapped ? ' unmapped' : ''}`}
          value={fieldId}
          onChange={(e) => data.setFieldMapping(concept.key, e.target.value)}
          aria-label={`Map ${concept.label} to Salesforce field`}
        >
          <option value="">— Select a field —</option>
          {opts.map((f) => (
            <option key={f.id} value={String(f.id)}>
              {f.field_label || f.field_api_name}
              {f.is_custom ? ' · Custom' : ''}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}
