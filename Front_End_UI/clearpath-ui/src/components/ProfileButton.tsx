import { ProfileDropdown } from './profile/ProfileDropdown'

/* Shim — the unified ProfileDropdown replaced this file. Kept as a
 * thin re-export so existing imports across the app keep working. */
export const ProfileButton = () => <ProfileDropdown variant="staff" />

export default ProfileButton
