/**
 * TwilioDeviceContext — Provides shared Twilio Device state to the component tree.
 *
 * Used by both the TwilioDeviceWidget (floating softphone indicator) and the
 * AutoDialer page (to sync call state with the claim modal).
 */

import { createContext, useContext, type ReactNode } from 'react'
import { useTwilioDevice, type TwilioDeviceState } from '../hooks/useTwilioDevice'

const DIALER_MODE = import.meta.env.VITE_DIALER_MODE || 'ctm'

const TwilioDeviceContext = createContext<TwilioDeviceState | null>(null)

export function TwilioDeviceProvider({ children }: { children: ReactNode }) {
  const enabled = DIALER_MODE === 'standalone'
  const device = useTwilioDevice(enabled)

  return (
    <TwilioDeviceContext.Provider value={device}>
      {children}
    </TwilioDeviceContext.Provider>
  )
}

export function useTwilioDeviceContext(): TwilioDeviceState | null {
  return useContext(TwilioDeviceContext)
}
