import { FacilityCheatSheet } from '../../FacilityCheatSheet'

interface CheatSheetModalProps {
  facilityName: string
  onClose: () => void
}

/**
 * Thin wrapper around the existing <FacilityCheatSheet/> component.
 * Today the cheat sheet supplies its own overlay + close button, so this
 * wrapper just forwards props. Kept as a separate file for symmetry with
 * the rest of the dialer modal directory and so the dialer-modal shell
 * vocabulary can be applied here later if FacilityCheatSheet ever loses
 * its built-in chrome.
 */
export const CheatSheetModal = ({ facilityName, onClose }: CheatSheetModalProps) => {
  return <FacilityCheatSheet facilityName={facilityName} onClose={onClose} />
}
