import { useNavigate } from 'react-router-dom'

export function useDemoLogin() {
  const navigate = useNavigate()

  const handleDemoClick = () => {
    navigate('/company/contact')
  }

  return { handleDemoClick, isDemoLoading: false, showSplash: false, errorMsg: null as string | null }
}
