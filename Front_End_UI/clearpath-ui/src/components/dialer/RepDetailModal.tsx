import { useState } from 'react'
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
    <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-navy-800 rounded-lg w-full max-w-4xl max-h-[90vh] overflow-hidden flex flex-col">
        {/* Header */}
        <div className="flex justify-between items-center px-6 py-4 border-b border-navy-600/30">
          <div>
            <h2 className="text-2xl font-bold text-cyan-400">{rep.rep_name || `Rep ${rep.rep_id}`}</h2>
            <p className="text-xs text-gray-500 mt-1">{rep.email || 'No email'}</p>
          </div>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-white text-2xl leading-none w-8 h-8 flex items-center justify-center rounded hover:bg-navy-700/50"
            title="Close"
          >
            ✕
          </button>
        </div>

        {/* Tabs */}
        <div className="flex gap-4 px-6 py-3 border-b border-navy-600/30 bg-navy-900/30">
          {tabs.map(tab => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === tab.id
                  ? 'bg-cyan-500/30 text-cyan-400 border border-cyan-500/50'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/30'
              }`}
            >
              {tab.label}
              {tab.count !== undefined && <span className="ml-2 text-xs bg-navy-600/50 px-2 py-1 rounded">{tab.count}</span>}
            </button>
          ))}
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-6">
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
