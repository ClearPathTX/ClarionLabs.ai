import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { useLocation, useNavigationType } from 'react-router-dom'

interface NavHistoryContextValue {
  previousPath: string | null
  historyStack: string[]
}

const NavHistoryContext = createContext<NavHistoryContextValue>({
  previousPath: null,
  historyStack: [],
})

/**
 * Maintains a stack of visited paths so BackButton can tell the user where
 * Back will take them. Reacts to PUSH / POP / REPLACE from react-router so
 * the stack stays in sync after `navigate(-1)`.
 */
export function NavHistoryProvider({ children }: { children: ReactNode }) {
  const location = useLocation()
  const navigationType = useNavigationType()
  const [stack, setStack] = useState<string[]>([location.pathname])

  useEffect(() => {
    setStack((prev) => {
      const top = prev[prev.length - 1]
      if (top === location.pathname) return prev

      if (navigationType === 'PUSH') {
        return [...prev, location.pathname]
      }
      if (navigationType === 'POP') {
        // Back navigation: drop the top of the stack.
        const popped = prev.slice(0, -1)
        // If the new top matches the new location we're consistent; otherwise
        // the user likely hit browser-forward or reloaded mid-session — reset.
        if (popped[popped.length - 1] === location.pathname) {
          return popped
        }
        return [location.pathname]
      }
      if (navigationType === 'REPLACE') {
        return [...prev.slice(0, -1), location.pathname]
      }
      return prev
    })
  }, [location.pathname, navigationType])

  const previousPath = stack.length >= 2 ? stack[stack.length - 2] : null

  return (
    <NavHistoryContext.Provider value={{ previousPath, historyStack: stack }}>
      {children}
    </NavHistoryContext.Provider>
  )
}

export function useNavHistory() {
  return useContext(NavHistoryContext)
}
