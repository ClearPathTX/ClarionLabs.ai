import { ProfileDropdown } from '../profile/ProfileDropdown'

/* Shim - the unified ProfileDropdown replaced this file. Tour state now
 * lives in TourContext, so the dropdown reads useTour() directly and no
 * per-page wiring is needed. */
export const SaaSProfileButton = () => (
  <ProfileDropdown variant="saas" tourTarget />
)

export default SaaSProfileButton
