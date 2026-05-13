import {
  createContext,
  useContext,
  useState,
  useMemo,
  type ReactNode,
  type Dispatch,
  type SetStateAction,
} from 'react'

export type MessengerTab = 'dms' | 'rooms'

interface MessengerWidgetContextValue {
  isOpen: boolean
  setIsOpen: Dispatch<SetStateAction<boolean>>
  activeTab: MessengerTab
  setActiveTab: Dispatch<SetStateAction<MessengerTab>>
  /** id of the user whose DM thread is open, or null for the conversation list */
  selectedUserId: number | null
  setSelectedUserId: Dispatch<SetStateAction<number | null>>
  /** id of the room whose thread is open, or null for the room list */
  selectedRoomId: number | null
  setSelectedRoomId: Dispatch<SetStateAction<number | null>>
  /** When true, show the in-widget user search to start a new DM */
  isComposing: boolean
  setIsComposing: Dispatch<SetStateAction<boolean>>
}

const MessengerWidgetContext = createContext<MessengerWidgetContextValue | null>(null)

export function MessengerWidgetProvider({ children }: { children: ReactNode }) {
  const [isOpen, setIsOpen] = useState(false)
  const [activeTab, setActiveTab] = useState<MessengerTab>('dms')
  const [selectedUserId, setSelectedUserId] = useState<number | null>(null)
  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null)
  const [isComposing, setIsComposing] = useState(false)

  const value = useMemo<MessengerWidgetContextValue>(
    () => ({
      isOpen,
      setIsOpen,
      activeTab,
      setActiveTab,
      selectedUserId,
      setSelectedUserId,
      selectedRoomId,
      setSelectedRoomId,
      isComposing,
      setIsComposing,
    }),
    [isOpen, activeTab, selectedUserId, selectedRoomId, isComposing],
  )

  return (
    <MessengerWidgetContext.Provider value={value}>
      {children}
    </MessengerWidgetContext.Provider>
  )
}

export function useMessengerWidget(): MessengerWidgetContextValue {
  const ctx = useContext(MessengerWidgetContext)
  if (!ctx) {
    throw new Error('useMessengerWidget must be used within a MessengerWidgetProvider')
  }
  return ctx
}
