import { ProfileDropdown } from '../profile/ProfileDropdown'

/* Shim — the unified ProfileDropdown replaced this file. Kept as a
 * thin re-export so existing imports across the app keep working. */
export const SaaSProfileButton = ({
  onStartTour,
}: {
  onStartTour?: () => void
  /** Legacy prop kept for caller compatibility; never wired even before
   *  unification. */
  onShowChecklist?: () => void
} = {}) => (
  <ProfileDropdown variant="saas" onStartTour={onStartTour} tourTarget />
)

export default SaaSProfileButton
