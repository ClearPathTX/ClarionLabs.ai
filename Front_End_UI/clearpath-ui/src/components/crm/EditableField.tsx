import React, { useState, useRef, useEffect, createContext, useContext } from 'react'
import { AlertCircle, Pencil, Check, X } from 'lucide-react'

/**
 * Page-edit-mode context. When the lead detail (or any other multi-field
 * form page) wraps its EditableFields in
 *   <EditableFieldPageEditModeContext.Provider value={true}>
 * every EditableField inside renders in alwaysOpen mode without having
 * to thread the prop through 60+ call sites. The per-field `alwaysOpen`
 * prop still wins if explicitly set, so individual fields can be pinned
 * open even when page mode is off.
 */
export const EditableFieldPageEditModeContext = createContext<boolean>(false)
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import {
  validateDate,
  validateDateTime,
  phoneSchema,
  emailSchema,
  zipSchema,
} from '../../lib/validators'

// Lightweight wrappers in the EditableField validate contract:
//   (value: string) => string | undefined
// Empty strings pass through (clearing a field doesn't trip validation —
// the parent form decides whether blank is acceptable via `required`).
const validatePhone = (value: string): string | undefined => {
  if (value === '') return undefined
  const result = phoneSchema.safeParse(value)
  return result.success ? undefined : result.error.issues[0]?.message ?? 'Invalid phone'
}
const validateEmail = (value: string): string | undefined => {
  if (value === '') return undefined
  const result = emailSchema.safeParse(value)
  return result.success ? undefined : result.error.issues[0]?.message ?? 'Invalid email'
}
const validateZip = (value: string): string | undefined => {
  if (value === '') return undefined
  const result = zipSchema.safeParse(value)
  return result.success ? undefined : result.error.issues[0]?.message ?? 'Invalid zip'
}

interface EditableFieldProps {
  label: string
  value: string | number | boolean | null | undefined
  fieldKey: string
  onSave: (key: string, value: string | number | boolean | null) => Promise<void>
  type?: 'text' | 'number' | 'date' | 'datetime' | 'select' | 'textarea' | 'checkbox' | 'phone' | 'email' | 'url' | 'currency'
  options?: { value: string; label: string }[]
  placeholder?: string
  disabled?: boolean
  className?: string
  /**
   * Optional client-side validator. Receives the raw input string the
   * user typed and returns an error message string to display inline,
   * or undefined when the input is acceptable. Runs on Save (Enter or
   * the green check button) before `onSave` is invoked — if validation
   * fails, `onSave` is NOT called and the field stays in edit mode with
   * the error visible. Compose with the shared Zod schemas in
   * `src/lib/validators.ts` for consistent format checks across forms.
   *
   * Example:
   *   validate={(v) => emailSchema.safeParse(v).success ? undefined : 'Invalid email'}
   */
  validate?: (value: string) => string | undefined
  /** Visual cue + asterisk on the label; doesn't itself enforce non-empty. */
  required?: boolean
  /**
   * "Page edit mode" — when true, the field renders its input directly
   * (no click-to-edit tile). Used by the lead detail page's "Edit page"
   * toggle so all fields are simultaneously open and a single floating
   * Save All button commits everything. Auto-save on blur still works
   * for tab-flow; the floating button is a "flush in-progress edits +
   * confirm" affordance.
   */
  alwaysOpen?: boolean | null
}

export const EditableField: React.FC<EditableFieldProps> = ({
  label,
  value,
  fieldKey,
  onSave,
  type = 'text',
  options = [],
  placeholder = '',
  disabled = false,
  className = '',
  validate,
  required = false,
  alwaysOpen: alwaysOpenProp,
}) => {
  // Page-mode context provides a default alwaysOpen for every field
  // inside its provider. Per-field prop wins when explicitly set.
  const pageEditMode = useContext(EditableFieldPageEditModeContext)
  const alwaysOpen = alwaysOpenProp ?? pageEditMode

  // alwaysOpen forces edit mode from mount. Disabled fields stay
  // read-only even in alwaysOpen mode — they're disabled for a reason
  // (computed value, no-write capability, etc.).
  const [isEditing, setIsEditing] = useState(alwaysOpen && !disabled)
  const [editValue, setEditValue] = useState<string>(formatValueForEdit(value, type))
  const [isSaving, setIsSaving] = useState(false)
  // Inline validation error. Cleared on every keystroke + on cancel so the
  // user gets immediate feedback that their next edit is being considered.
  const [validationError, setValidationError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(null)
  // When true on next blur, skip the auto-save (the user explicitly
  // canceled with Escape or the X button). Flipped back to false after
  // the blur fires so the next genuine focus-loss saves again.
  const skipBlurSaveRef = useRef(false)

  function formatValueForEdit(val: string | number | boolean | null | undefined, fieldType: string): string {
    if (val === null || val === undefined) return ''
    if (fieldType === 'checkbox') return String(val)
    if (fieldType === 'currency' && typeof val === 'number') return val.toFixed(2)
    if (fieldType === 'date' && typeof val === 'string') {
      const date = new Date(val)
      return date.toISOString().split('T')[0]
    }
    if (fieldType === 'datetime' && typeof val === 'string') {
      const date = new Date(val)
      return date.toISOString().slice(0, 16)
    }
    return String(val)
  }

  function formatValueForDisplay(val: string | number | boolean | null | undefined, fieldType: string): string {
    if (val === null || val === undefined || val === '') return '—'
    if (fieldType === 'checkbox') return val ? 'Yes' : 'No'
    if (fieldType === 'currency' && typeof val === 'number') return `$${val.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    if (fieldType === 'phone' && typeof val === 'string') {
      const digits = val.replace(/\D/g, '')
      if (digits.length === 10) return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`
      return val
    }
    if ((fieldType === 'date' || fieldType === 'datetime') && typeof val === 'string') {
      const date = new Date(val)
      if (fieldType === 'datetime') return date.toLocaleString()
      return date.toLocaleDateString()
    }
    if (fieldType === 'url' && typeof val === 'string') {
      return val.length > 40 ? val.substring(0, 40) + '...' : val
    }
    // Select fields: show the human-friendly picklist label, not the raw
    // machine value (e.g. "Needs F/U" instead of "needs_followup"). Fall back
    // to the raw value if no matching option (which can happen for
    // legacy/migrated data). Flagler 2026-05-29 verification flagged
    // `needs_followup` showing in read mode where the badge above the page
    // shows the friendly label — fix is to look up the label here too.
    if (fieldType === 'select' && typeof val === 'string') {
      const match = options.find((opt) => opt.value === val)
      if (match) return match.label
      // Pretty up snake_case fallback so unmapped values still read cleanly.
      return val.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
    }
    return String(val)
  }

  useEffect(() => {
    if (isEditing && inputRef.current && !alwaysOpen) {
      // Auto-focus only when the user opens the editor explicitly (click
      // or Tab into the display tile). In alwaysOpen mode every field
      // mounts in edit mode and auto-focusing would steal focus from
      // whatever the user clicked.
      inputRef.current.focus()
    }
  }, [isEditing, alwaysOpen])

  // Keep isEditing synced with alwaysOpen so toggling Page Edit Mode on
  // and off flips every field at once. When the parent flips alwaysOpen
  // from true → false, we collapse back to display mode and discard any
  // pending unsaved edit (the floating Save All button is the user's
  // commit affordance — exiting page-edit mode without clicking it is a
  // bail-out).
  useEffect(() => {
    if (alwaysOpen && !disabled) {
      setIsEditing(true)
    } else if (!alwaysOpen) {
      setIsEditing(false)
      setEditValue(formatValueForEdit(value, type))
      setValidationError(null)
    }
    // value/type are stable per-field; we intentionally don't re-run on
    // those — only on the alwaysOpen flip.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alwaysOpen, disabled])

  // Reset editValue when the underlying value changes from outside (e.g.
  // after Save All triggers a lead reload). Without this, the input
  // would still show the just-saved staleness after the parent refetches.
  useEffect(() => {
    if (!isEditing || alwaysOpen) {
      setEditValue(formatValueForEdit(value, type))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])

  // Listen for the page-level "save all dirty fields" command. The lead
  // detail page dispatches `editable-field:save-all` on a window event;
  // every mounted EditableField checks if its current editValue differs
  // from its source value and saves if so.
  //
  // The dispatcher passes a `promises: Promise<void>[]` array in the
  // event's `detail` payload. Each field pushes its save promise onto
  // that array so the dispatcher can `Promise.all(...)` them before
  // reloading — replacing the previous setTimeout(400) heuristic that
  // could race past a slow save. Failures are caught per-field so one
  // failure doesn't poison the awaiting Promise.all.
  useEffect(() => {
    if (!alwaysOpen) return
    const handler = (event: Event) => {
      if (disabled) return
      if (editValue === formatValueForEdit(value, type)) return
      skipBlurSaveRef.current = true  // prevent double-save via the blur path
      const promise = handleSave().catch(err => {
        console.error(`[EditableField:save-all] ${fieldKey} failed:`, err)
        // Swallow so Promise.all() resolves rather than rejecting on
        // the first failure. Individual field errors still surface
        // via the inline validation/error UI.
      })
      const detail = (event as CustomEvent<{ promises?: Promise<void>[] }>).detail
      if (detail?.promises && Array.isArray(detail.promises)) {
        detail.promises.push(promise)
      }
    }
    window.addEventListener('editable-field:save-all', handler)
    return () => window.removeEventListener('editable-field:save-all', handler)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alwaysOpen, disabled, editValue, value, type, fieldKey])

  const handleEdit = () => {
    if (disabled) return
    setEditValue(formatValueForEdit(value, type))
    setIsEditing(true)
  }

  const handleCancel = () => {
    // Suppress the auto-save that onBlur would otherwise trigger as
    // focus leaves the input. Without this flag, clicking the X
    // cancel button or pressing Escape would still flush a save.
    skipBlurSaveRef.current = true
    setIsEditing(false)
    setEditValue(formatValueForEdit(value, type))
    setValidationError(null)
  }

  // Auto-save on blur — fires when focus moves out of the input (Tab to
  // the next field, click elsewhere on the page, etc.). Skips the save
  // when: (a) the user explicitly canceled, (b) the value didn't change,
  // or (c) a save is already in flight. Per-field-type considerations:
  //   - text/number/date/email/phone/url/currency/textarea: blur saves
  //   - checkbox / select: handled at value-change time (immediate save)
  //     because their "blur" semantics are messy (dropdowns close, toggles
  //     are click-driven). The blur path here is a safety net only.
  const handleBlur = () => {
    if (skipBlurSaveRef.current) {
      skipBlurSaveRef.current = false
      return
    }
    if (!isEditing || isSaving) return
    if (editValue === formatValueForEdit(value, type)) {
      // Nothing changed — just exit edit mode silently.
      setIsEditing(false)
      return
    }
    handleSave()
  }

  // Resolve which validator to run. Explicit `validate` prop wins;
  // otherwise auto-apply format validators based on `type` (date,
  // datetime, phone, email) and on `fieldKey` for zip (no dedicated
  // type, but the convention contact_zip/mailing_zip/etc. is stable).
  // Other types fall through to no validation, preserving Bundle 3's
  // backwards-compat contract for non-format callers.
  //
  // Bundle 5 expanded this beyond dates so the QA-reported gaps
  // (phone 'abc', email 'test@test', zip 'ASLDK') get caught on every
  // EditableField call site — there are 10+ phone/email/zip fields
  // in LeadDetailSalesforce and wiring `validate={...}` per site is
  // both noisy and easy to forget on the next field added.
  const effectiveValidate: ((v: string) => string | undefined) | undefined = (() => {
    if (validate) return validate
    if (type === 'date') return validateDate
    if (type === 'datetime') return validateDateTime
    if (type === 'phone') return validatePhone
    if (type === 'email') return validateEmail
    // Zip has no dedicated type; recognize by fieldKey suffix.
    if (/_zip$|^zip$/i.test(fieldKey)) return validateZip
    return undefined
  })()

  const handleSave = async () => {
    // Client-side validation gate — empty-string blanks always bypass
    // (field is being cleared, not entered); the parent form decides
    // whether that's OK via `required` rendering / submit-level checks.
    if (effectiveValidate && editValue !== '') {
      const message = effectiveValidate(editValue)
      if (message) {
        setValidationError(message)
        return
      }
    }
    setValidationError(null)

    setIsSaving(true)
    try {
      let saveValue: string | number | boolean | null = editValue

      if (type === 'number' || type === 'currency') {
        saveValue = editValue ? parseFloat(editValue) : null
      } else if (type === 'checkbox') {
        saveValue = editValue === 'true'
      } else if (editValue === '') {
        saveValue = null
      }

      await onSave(fieldKey, saveValue)
      setIsEditing(false)
    } catch (error) {
      console.error('Failed to save:', error)
    } finally {
      setIsSaving(false)
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && type !== 'textarea') {
      handleSave()
    } else if (e.key === 'Escape') {
      handleCancel()
    }
  }

  // Wraps the existing setEditValue to also clear any inline validation
  // error as the user types — they shouldn't have to save before seeing
  // their next attempt being considered fresh.
  const onChangeValue = (next: string) => {
    setEditValue(next)
    if (validationError) setValidationError(null)
  }

  // For Select + Checkbox, fire save immediately when the value changes.
  // These don't have reliable blur semantics (Radix Select trigger
  // doesn't emit a meaningful onBlur after the dropdown closes; checkbox
  // toggles are click-only with no focus loss) — so without an
  // immediate-save path, a user picking from a dropdown in alwaysOpen
  // mode would have to click Save All to commit. Auto-save aligns these
  // controls with the rest of the page-edit-mode UX.
  const handleImmediateSave = async (nextValue: string) => {
    setEditValue(nextValue)
    if (validationError) setValidationError(null)
    if (nextValue === formatValueForEdit(value, type)) return
    setIsSaving(true)
    try {
      let saveValue: string | number | boolean | null = nextValue
      if (type === 'checkbox') saveValue = nextValue === 'true'
      else if (nextValue === '') saveValue = null
      await onSave(fieldKey, saveValue)
      if (!alwaysOpen) setIsEditing(false)
    } catch (error) {
      console.error('Failed to save:', error)
    } finally {
      setIsSaving(false)
    }
  }

  const renderInput = () => {
    const baseInputClass = `w-full px-3 py-2 bg-(--surface) border ${
      validationError
        ? 'border-(--crit) focus:border-(--crit) focus:ring-(--crit)/20'
        : 'border-(--accent-line) focus:border-(--accent) focus:ring-(--accent)/20'
    } text-(--ink) rounded-lg focus:ring-2 focus:outline-none text-sm transition-all`

    if (type === 'select') {
      return (
        <Select
          value={editValue || '__none__'}
          onValueChange={(val) => {
            const next = val === '__none__' ? '' : val
            // In click-to-edit mode, just stage the value — user clicks
            // the green Save check to commit. In alwaysOpen mode, fire
            // immediately since Save All / blur won't reliably catch a
            // dropdown selection.
            if (alwaysOpen) handleImmediateSave(next)
            else onChangeValue(next)
          }}
        >
          <SelectTrigger className={baseInputClass}>
            <SelectValue placeholder={placeholder || 'Select...'} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__none__">{placeholder || 'Select...'}</SelectItem>
            {options.map((opt) => (
              <SelectItem key={opt.value} value={opt.value || `__opt_${opt.label}__`}>
                {opt.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )
    }

    if (type === 'textarea') {
      return (
        <textarea
          ref={inputRef as React.RefObject<HTMLTextAreaElement>}
          value={editValue}
          onChange={(e) => onChangeValue(e.target.value)}
          onKeyDown={handleKeyDown}
          onBlur={handleBlur}
          placeholder={placeholder}
          rows={3}
          className={baseInputClass + ' resize-none'}
        />
      )
    }

    if (type === 'checkbox') {
      return (
        <div className="flex items-center gap-3">
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              type="checkbox"
              checked={editValue === 'true'}
              onChange={(e) => {
                const next = e.target.checked ? 'true' : 'false'
                // Same rationale as Select above — checkboxes never blur
                // cleanly so the page-edit auto-save path needs a
                // direct hook on change.
                if (alwaysOpen) handleImmediateSave(next)
                else onChangeValue(next)
              }}
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-(--surface-3) peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-(--accent-soft) rounded-full peer peer-checked:after:translate-x-full rtl:peer-checked:after:-translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:start-[2px] after:bg-(--surface) after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-(--accent)"></div>
          </label>
          <span className="text-sm text-(--ink-soft) font-medium">
            {editValue === 'true' ? 'Yes' : 'No'}
          </span>
        </div>
      )
    }

    const inputType = type === 'currency' ? 'number' : type === 'phone' ? 'tel' : type

    return (
      <input
        ref={inputRef as React.RefObject<HTMLInputElement>}
        type={inputType}
        value={editValue}
        onChange={(e) => onChangeValue(e.target.value)}
        onKeyDown={handleKeyDown}
        onBlur={handleBlur}
        placeholder={placeholder}
        step={type === 'currency' ? '0.01' : undefined}
        aria-invalid={validationError ? 'true' : undefined}
        className={baseInputClass}
      />
    )
  }

  return (
    <div className={`group ${className}`}>
      <label className="block text-xs text-(--ink-soft) uppercase tracking-wider mb-2 font-semibold">
        {label}
        {required && <span className="text-(--crit) ml-1" aria-hidden="true">*</span>}
      </label>

      {isEditing ? (
        <div>
          <div className="flex items-start gap-2">
            <div className="flex-1">
              {renderInput()}
            </div>
            {/* Save/Cancel buttons are hidden in page-edit mode — the
                floating "Save All" button at the page level commits
                changes, and there's no display tile to "cancel back to."
                In single-field click-to-edit mode, both buttons stay
                visible so the user has explicit commit affordances. */}
            {!alwaysOpen && (
              <div className="flex items-center gap-1 pt-1">
                <button
                  onClick={handleSave}
                  disabled={isSaving}
                  className="p-2 bg-(--ok) hover:brightness-110 text-(--ink) rounded-lg transition-all disabled:opacity-50"
                  title="Save"
                >
                  <Check className="w-4 h-4" />
                </button>
                <button
                  onClick={handleCancel}
                  disabled={isSaving}
                  className="p-2 bg-(--surface-3) hover:bg-(--surface-3) text-(--ink-soft) rounded-lg transition-all border border-(--hairline-2)/40 disabled:opacity-50"
                  title="Cancel"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
          {validationError && (
            <div
              role="alert"
              className="mt-1.5 flex items-center gap-1.5 text-xs text-(--crit)"
            >
              <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
              <span>{validationError}</span>
            </div>
          )}
        </div>
      ) : (
        <div
          onClick={handleEdit}
          // Tabbable: Tab traversal across the lead-detail page lands on
          // each field in turn. Focus opens edit mode immediately so the
          // user can type without an extra Enter — matches the
          // "Salesforce-style inline tab edit" the client asked for.
          // Disabled fields are pulled out of the tab order.
          tabIndex={disabled ? -1 : 0}
          role={disabled ? undefined : 'button'}
          aria-label={disabled ? undefined : `Edit ${label}`}
          onFocus={() => { if (!disabled) handleEdit() }}
          onKeyDown={(e) => {
            // Enter / Space on the display tile = open editor. Plain
            // Tab keeps default behavior so focus flows to the next
            // field naturally.
            if ((e.key === 'Enter' || e.key === ' ') && !disabled) {
              e.preventDefault()
              handleEdit()
            }
          }}
          className={`
            flex items-center justify-between px-3 py-2 rounded-lg transition-all
            focus:outline-none focus:ring-2 focus:ring-(--accent)/30 focus:border-(--accent)/40
            ${disabled
              ? 'bg-(--surface) text-(--ink-mute) cursor-not-allowed border border-(--hairline-2)/20'
              : 'bg-(--surface-2) hover:bg-(--surface-3) cursor-pointer border border-transparent hover:border-(--accent)/25'
            }
          `}
        >
          <span className={`text-sm font-medium ${value ? 'text-(--ink)' : 'text-(--ink-mute)'}`}>
            {type === 'url' && value ? (
              <a
                href={String(value)}
                target="_blank"
                rel="noopener noreferrer"
                className="text-(--accent) hover:text-(--accent) underline decoration-cyan-500/30 hover:decoration-cyan-400"
                onClick={(e) => e.stopPropagation()}
              >
                {formatValueForDisplay(value, type)}
              </a>
            ) : (
              formatValueForDisplay(value, type)
            )}
          </span>
          {!disabled && (
            <Pencil className="w-4 h-4 text-(--ink-mute) opacity-0 group-hover:opacity-100 transition-opacity" />
          )}
        </div>
      )}
    </div>
  )
}
