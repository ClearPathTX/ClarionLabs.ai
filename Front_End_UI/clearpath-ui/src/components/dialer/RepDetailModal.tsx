import { useState } from 'react'
import { X } from 'lucide-react'
import type { RepSessionStatus } from '../../services/dialerAdminApi'
import { ProfileTab } from './ProfileTab'
import { LeadsTab } from './LeadsTab'
import { CallsTab } from './CallsTab'
import { PerformanceTab } from './PerformanceTab'
import { HistoryTab } from './HistoryTab'

interface RepDetailModalProps {
  rep: RepSessionStatus
  onClose: () => void
}

type TabType = 'profile' | 'leads' | 'calls' | 'performance' | 'history'

export const RepDetailModal = ({ rep, onClose }: RepDetailModalProps) => {
  const [activeTab, setActiveTab] = useState<TabType>('profile')

  const tabs: { id: TabType; label: string; count?: number }[] = [
    { id: 'profile', label: 'Profile' },
    { id: 'leads', label: 'Leads', count: rep.queue_depth },
    { id: 'calls', label: 'Calls', count: rep.active_calls },
    { id: 'performance', label: 'Performance' },
    { id: 'history', label: 'History' },
  ]

  return (
    <div
      className="dialer-modal-overlay"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="dialer-modal xl" onClick={(e) => e.stopPropagation()}>
        <div className="dialer-modal-head">
          <div className="dialer-modal-title">
            <span>{rep.rep_name || `Rep ${rep.rep_id}`}</span>
            <span className="dialer-modal-title-sub">{rep.email || 'No email'}</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="dialer-modal-close"
            aria-label="Close rep detail"
          >
            <X size={16} />
          </button>
        </div>

        <div
          className="dialer-tabs"
          role="tablist"
          style={{ margin: '14px 22px 0', alignSelf: 'flex-start' }}
        >
          {tabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              onClick={() => setActiveTab(tab.id)}
              aria-current={activeTab === tab.id ? 'page' : undefined}
              className="dialer-tab"
            >
              {tab.label}
              {tab.count !== undefined && (
                <span className="dialer-tab-count">{tab.count}</span>
              )}
            </button>
          ))}
        </div>

        <div className="dialer-modal-body">
          {activeTab === 'profile' && <ProfileTab rep={rep} />}
          {activeTab === 'leads' && <LeadsTab rep={rep} />}
          {activeTab === 'calls' && <CallsTab rep={rep} />}
          {activeTab === 'performance' && <PerformanceTab rep={rep} />}
          {activeTab === 'history' && <HistoryTab rep={rep} />}
        </div>
      </div>
    </div>
  )
}
