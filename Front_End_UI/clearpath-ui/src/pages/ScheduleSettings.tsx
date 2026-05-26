/**
 * ScheduleSettings — per-org scheduling config.
 *
 * Two tabs:
 *   1. Constraint profile — target headcount, priority days, hard rules
 *   2. Rep attributes — per-user tier, director flag, preferred shift, group
 *
 * Both feed the rotation builder. Changes save to PATCH endpoints.
 */
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronLeft } from 'lucide-react'

import { GlobalNav } from '../components/navigation/GlobalNav'
import { ConstraintProfileEditor } from '../components/schedule/ConstraintProfileEditor'
import { RepAttributeEditor } from '../components/schedule/RepAttributeEditor'


export function ScheduleSettings() {
  const navigate = useNavigate()
  const isSaas = window.location.pathname.startsWith('/saas/')
  const rotationsPath = isSaas ? '/saas/schedule/rotations' : '/schedule/rotations'

  const [tab, setTab] = useState<'profile' | 'reps'>('profile')

  return (
    <div className="min-h-screen bg-gray-50">
      <GlobalNav />
      <main className="mx-auto max-w-6xl px-4 py-6">
        <button
          type="button"
          onClick={() => navigate(rotationsPath)}
          className="mb-3 flex items-center gap-1 text-sm text-blue-600 hover:underline"
        >
          <ChevronLeft className="h-4 w-4" />
          Back to rotations
        </button>

        <h1 className="mb-1 text-xl font-bold">Schedule settings</h1>
        <p className="mb-4 text-sm text-gray-600">
          Constraint profile + rep attributes feed the rotation builder.
        </p>

        <div className="mb-3 flex gap-2 border-b border-gray-200">
          <button
            type="button"
            onClick={() => setTab('profile')}
            className={`px-3 py-2 text-sm font-medium ${
              tab === 'profile'
                ? 'border-b-2 border-blue-600 text-blue-600'
                : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            Constraint profile
          </button>
          <button
            type="button"
            onClick={() => setTab('reps')}
            className={`px-3 py-2 text-sm font-medium ${
              tab === 'reps'
                ? 'border-b-2 border-blue-600 text-blue-600'
                : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            Rep attributes
          </button>
        </div>

        {tab === 'profile' ? <ConstraintProfileEditor /> : <RepAttributeEditor />}
      </main>
    </div>
  )
}
