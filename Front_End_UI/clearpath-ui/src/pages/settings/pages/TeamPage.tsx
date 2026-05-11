import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { TeamPanel } from '../../saas/SaaSTeamManagement'

export function TeamPage() {
  return (
    <>
      <PageBar
        eyebrow="05 · Access"
        title="Team"
        tag="Invite teammates and manage their workspace roles, permissions, and access scopes."
        right={
          <span className="preview-chip">
            <Icon name="info" size={11} /> Stats — preview
          </span>
        }
      />

      {/* Stats tiles — preview visuals; counts wired up once a team-stats endpoint ships */}
      <div className="team-grid">
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="users" size={12} />Members</div>
          <div className="team-stat-val">—</div>
          <div className="team-stat-sub mute">Live count below</div>
        </div>
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="crown" size={12} />Admins &amp; Owners</div>
          <div className="team-stat-val">—</div>
          <div className="team-stat-sub mute">Inferred from roster</div>
        </div>
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="mail" size={12} />Pending invites</div>
          <div className="team-stat-val">—</div>
          <div className="team-stat-sub mute">Coming soon</div>
        </div>
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="activity" size={12} />Active · 7d</div>
          <div className="team-stat-val">—</div>
          <div className="team-stat-sub mute">Coming soon</div>
        </div>
      </div>

      {/* Live roster — uses the existing TeamPanel */}
      <div className="team-roster-wrap">
        <div className="team-roster-head">
          <div className="team-roster-title">
            <Icon name="users" size={18} />
            Roster
          </div>
        </div>
        <div style={{ padding: 16 }}>
          <TeamPanel />
        </div>
      </div>
    </>
  )
}
