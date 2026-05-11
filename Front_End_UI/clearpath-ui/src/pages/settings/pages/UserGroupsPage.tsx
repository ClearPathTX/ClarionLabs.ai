import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { UserGroupsPanel } from '../../saas/SaaSUserGroups'

interface PermRow {
  label: string
  admin: boolean
  editor: boolean
  viewer: boolean
  ownerShadow: boolean
}

const PERMISSIONS: PermRow[] = [
  { label: 'View dashboards',           admin: true,  editor: true,  viewer: true,  ownerShadow: true  },
  { label: 'Edit dashboards & widgets', admin: true,  editor: true,  viewer: false, ownerShadow: false },
  { label: 'Manage connections',        admin: true,  editor: false, viewer: false, ownerShadow: false },
  { label: 'Edit Salesforce mapping',   admin: true,  editor: false, viewer: false, ownerShadow: false },
  { label: 'Invite & remove members',   admin: true,  editor: false, viewer: false, ownerShadow: false },
  { label: 'Export raw data',           admin: true,  editor: true,  viewer: false, ownerShadow: true  },
  { label: 'View audit log',            admin: true,  editor: false, viewer: false, ownerShadow: true  },
  { label: 'Manage billing',            admin: false, editor: false, viewer: false, ownerShadow: false },
]

function Cell({ on }: { on: boolean }) {
  return (
    <span className={`perm-cell ${on ? 'on' : 'off'}`} aria-label={on ? 'allowed' : 'denied'}>
      <Icon name={on ? 'check' : 'x'} size={12} />
    </span>
  )
}

export function UserGroupsPage() {
  return (
    <>
      <PageBar
        eyebrow="06 · Access scopes"
        title="User Groups"
        tag="Bundle teammates into scoped groups. Group permissions cascade onto every member; member-level overrides take precedence."
      />

      {/* Existing group CRUD (wired) */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="user_group" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">G.1 · Active groups</div>
            <h3 className="card-title">Groups</h3>
            <p className="card-sub">Each group has a base role and a data scope. Create, edit, and assign members below.</p>
          </div>
        </div>
        <UserGroupsPanel />
      </div>

      {/* Permission matrix — preview */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon warm"><Icon name="shield" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">
              G.2 · Capability matrix <span className="preview-chip">Preview</span>
            </div>
            <h3 className="card-title">Role permissions</h3>
            <p className="card-sub">What each role can do across the workspace. Capability-level editing is rolling out.</p>
          </div>
        </div>
        <div className="perm-matrix">
          <div className="perm-head">
            <span>Capability</span>
            <span>Admin</span>
            <span>Editor</span>
            <span>Viewer</span>
            <span>Owner-shadow</span>
          </div>
          {PERMISSIONS.map((p) => (
            <div key={p.label} className="perm-row">
              <span className="perm-label">{p.label}</span>
              <Cell on={p.admin} />
              <Cell on={p.editor} />
              <Cell on={p.viewer} />
              <Cell on={p.ownerShadow} />
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
