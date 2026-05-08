import { X, UserPlus, Edit, Loader2 } from 'lucide-react'

interface CreateForm {
  email: string
  password: string
  fullName: string
}

interface EditForm {
  fullName: string
  password: string
  isActive: boolean
}

interface EditingRepLite {
  id: number
  email: string
  full_name?: string | null
  is_active?: boolean | null
}

type RepEditorModalProps =
  | {
      mode: 'create'
      form: CreateForm
      onChange: (next: CreateForm) => void
      loading: boolean
      onSubmit: () => void | Promise<void>
      onClose: () => void
    }
  | {
      mode: 'edit'
      rep: EditingRepLite
      form: EditForm
      onChange: (next: EditForm) => void
      loading: boolean
      onSubmit: () => void | Promise<void>
      onClose: () => void
    }

export const RepEditorModal = (props: RepEditorModalProps) => {
  const isCreate = props.mode === 'create'

  return (
    <div
      className="dialer-modal-overlay"
      onClick={(e) => { if (e.target === e.currentTarget) props.onClose() }}
    >
      <div className="dialer-modal sm" onClick={(e) => e.stopPropagation()}>
        <div className="dialer-modal-head">
          <div className="dialer-modal-title">
            <span className="inline-flex items-center gap-2">
              {isCreate ? (
                <UserPlus className="w-5 h-5" style={{ color: 'var(--accent)' }} />
              ) : (
                <Edit className="w-5 h-5" style={{ color: 'var(--accent)' }} />
              )}
              {isCreate ? 'Create New Rep' : 'Edit Rep'}
            </span>
            {!isCreate && (
              <span className="dialer-modal-title-sub">{props.rep.email}</span>
            )}
          </div>
          <button
            type="button"
            onClick={props.onClose}
            className="dialer-modal-close"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        <div className="dialer-modal-body">
          {isCreate ? (
            <>
              <label className="dialer-field">
                <span className="dialer-field-label">Full Name</span>
                <input
                  type="text"
                  className="dialer-input"
                  value={props.form.fullName}
                  onChange={(e) => props.onChange({ ...props.form, fullName: e.target.value })}
                  placeholder="John Doe"
                  autoComplete="name"
                />
              </label>
              <label className="dialer-field">
                <span className="dialer-field-label">Email</span>
                <input
                  type="email"
                  className="dialer-input"
                  value={props.form.email}
                  onChange={(e) => props.onChange({ ...props.form, email: e.target.value })}
                  placeholder="john@example.com"
                  autoComplete="email"
                />
              </label>
              <label className="dialer-field">
                <span className="dialer-field-label">Password</span>
                <input
                  type="password"
                  className="dialer-input"
                  value={props.form.password}
                  onChange={(e) => props.onChange({ ...props.form, password: e.target.value })}
                  placeholder="********"
                  autoComplete="new-password"
                />
              </label>
            </>
          ) : (
            <>
              <label className="dialer-field">
                <span className="dialer-field-label">Email (read-only)</span>
                <input
                  type="email"
                  className="dialer-input"
                  value={props.rep.email}
                  disabled
                />
              </label>
              <label className="dialer-field">
                <span className="dialer-field-label">Full Name</span>
                <input
                  type="text"
                  className="dialer-input"
                  value={props.form.fullName}
                  onChange={(e) => props.onChange({ ...props.form, fullName: e.target.value })}
                  placeholder="John Doe"
                />
              </label>
              <label className="dialer-field">
                <span className="dialer-field-label">
                  New Password (leave blank to keep current)
                </span>
                <input
                  type="password"
                  className="dialer-input"
                  value={props.form.password}
                  onChange={(e) => props.onChange({ ...props.form, password: e.target.value })}
                  placeholder="********"
                  autoComplete="new-password"
                />
              </label>
              <label className="flex items-center gap-3 cursor-pointer">
                <input
                  type="checkbox"
                  className="dialer-checkbox"
                  checked={props.form.isActive}
                  onChange={(e) => props.onChange({ ...props.form, isActive: e.target.checked })}
                />
                <span style={{ color: 'var(--ink-soft)' }}>Active</span>
              </label>
            </>
          )}
        </div>

        <div className="dialer-modal-foot">
          <button
            type="button"
            onClick={props.onClose}
            className="dialer-btn dialer-btn-ghost"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={props.onSubmit}
            disabled={props.loading}
            className="dialer-btn dialer-btn-primary"
          >
            {props.loading && <Loader2 size={16} className="animate-spin" />}
            {isCreate ? 'Create Rep' : 'Save Changes'}
          </button>
        </div>
      </div>
    </div>
  )
}
