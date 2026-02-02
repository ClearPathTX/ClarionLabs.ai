import React, { useState, useRef, useEffect } from 'react'
import { Pencil, Check, X } from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'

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
  className = ''
}) => {
  const [isEditing, setIsEditing] = useState(false)
  const [editValue, setEditValue] = useState<string>(formatValueForEdit(value, type))
  const [isSaving, setIsSaving] = useState(false)
  const inputRef = useRef<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(null)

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
    return String(val)
  }

  useEffect(() => {
    if (isEditing && inputRef.current) {
      inputRef.current.focus()
    }
  }, [isEditing])

  const handleEdit = () => {
    if (disabled) return
    setEditValue(formatValueForEdit(value, type))
    setIsEditing(true)
  }

  const handleCancel = () => {
    setIsEditing(false)
    setEditValue(formatValueForEdit(value, type))
  }

  const handleSave = async () => {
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

  const renderInput = () => {
    const baseInputClass = "w-full px-4 py-2.5 bg-navy-900/80 border-2 border-cyan-500/50 text-white rounded-xl focus:ring-2 focus:ring-cyan-500/30 focus:border-cyan-500 focus:outline-none text-sm transition-all shadow-inner"

    if (type === 'select') {
      return (
        <Select
          value={editValue || '__none__'}
          onValueChange={(val: string) => setEditValue(val === '__none__' ? '' : val)}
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
          onChange={(e) => setEditValue(e.target.value)}
          onKeyDown={handleKeyDown}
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
              onChange={(e) => setEditValue(e.target.checked ? 'true' : 'false')}
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-navy-700 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-cyan-500/30 rounded-full peer peer-checked:after:translate-x-full rtl:peer-checked:after:-translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:start-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-cyan-500"></div>
          </label>
          <span className="text-sm text-gray-300 font-medium">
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
        onChange={(e) => setEditValue(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
        step={type === 'currency' ? '0.01' : undefined}
        className={baseInputClass}
      />
    )
  }

  return (
    <div className={`group ${className}`}>
      <label className="block text-xs text-gray-400 uppercase tracking-wider mb-2 font-semibold">
        {label}
      </label>

      {isEditing ? (
        <div className="flex items-start gap-2">
          <div className="flex-1">
            {renderInput()}
          </div>
          <div className="flex items-center gap-1 pt-1">
            <button
              onClick={handleSave}
              disabled={isSaving}
              className="p-2.5 bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-white rounded-xl transition-all shadow-lg shadow-green-500/25 disabled:opacity-50"
              title="Save"
            >
              <Check className="w-4 h-4" />
            </button>
            <button
              onClick={handleCancel}
              disabled={isSaving}
              className="p-2.5 bg-navy-700/80 hover:bg-navy-600 text-gray-300 rounded-xl transition-all border border-navy-600/50 disabled:opacity-50"
              title="Cancel"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      ) : (
        <div
          onClick={handleEdit}
          className={`
            flex items-center justify-between px-4 py-2.5 rounded-xl transition-all
            ${disabled
              ? 'bg-navy-900/30 text-gray-500 cursor-not-allowed border border-navy-700/30'
              : 'bg-navy-800/60 hover:bg-navy-700/60 cursor-pointer border-2 border-transparent hover:border-cyan-500/30 group-hover:shadow-lg group-hover:shadow-cyan-500/5'
            }
          `}
        >
          <span className={`text-sm font-medium ${value ? 'text-white' : 'text-gray-500'}`}>
            {type === 'url' && value ? (
              <a
                href={String(value)}
                target="_blank"
                rel="noopener noreferrer"
                className="text-cyan-400 hover:text-cyan-300 underline decoration-cyan-500/30 hover:decoration-cyan-400"
                onClick={(e) => e.stopPropagation()}
              >
                {formatValueForDisplay(value, type)}
              </a>
            ) : (
              formatValueForDisplay(value, type)
            )}
          </span>
          {!disabled && (
            <Pencil className="w-4 h-4 text-gray-500 opacity-0 group-hover:opacity-100 transition-opacity" />
          )}
        </div>
      )}
    </div>
  )
}
