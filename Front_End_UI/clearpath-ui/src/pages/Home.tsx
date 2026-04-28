import { useEffect, useState } from 'react'
import { ProfileButton } from '../components/ProfileButton'
import NotificationBell from '../components/NotificationBell'
import { MissionControl } from '../components/mission-control/MissionControl'
import { authApi } from '../services/authApi'
import { getVisibleCategories } from '../config/modules'

/* ============================================================
 * Home — internal staff Command Center
 * ------------------------------------------------------------
 * Thin wrapper around MissionControl. The internal config + the
 * legacy ProfileButton (which routes Settings → /settings,
 * Logout → /login) are bound here.
 * ============================================================ */
export const Home = () => {
  const [user, setUser] = useState(authApi.getUser())

  // Refresh user data from backend on mount.
  useEffect(() => {
    const refreshUser = async () => {
      try {
        const freshUser = await authApi.getCurrentUser()
        authApi.setUser(freshUser)
        setUser(freshUser)
      } catch (err) {
        console.error('Failed to refresh user:', err)
      }
    }
    refreshUser()
  }, [])

  const categories = getVisibleCategories()
  const firstName = user?.full_name?.split(' ')[0] ?? user?.email?.split('@')[0] ?? 'there'

  return (
    <MissionControl
      userFirstName={firstName}
      categories={categories}
      notificationSlot={<NotificationBell />}
      profileSlot={<ProfileButton />}
      analystPath="/analyst"
    />
  )
}

export default Home
