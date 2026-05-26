/**
 * TwilioDeviceContext — Provides shared Twilio Device state to the component tree.
 *
 * Used by both the TwilioDeviceWidget (floating softphone indicator) and the
 * AutoDialer page (to sync call state with the claim modal).
 */

import { createContext, useContext, type ReactNode } from 'react'
import { useTwilioDevice, type TwilioDeviceState } from '../hooks/useTwilioDevice'

const TwilioDeviceContext = createContext<TwilioDeviceState | null>(null)

export function TwilioDeviceProvider({ children }: { children: ReactNode }) {
  // Dialer is standalone-only. Always register a Twilio Device.
  const device = useTwilioDevice(true)

  return (
    <TwilioDeviceContext.Provider value={device}>
      {children}
    </TwilioDeviceContext.Provider>
  )
}

export function useTwilioDeviceContext(): TwilioDeviceState | null {
  return useContext(TwilioDeviceContext)
}
