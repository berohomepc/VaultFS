import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import axios from 'axios'
import { useAuthStore } from '../stores/authStore'

function isTokenExpired(token) {
  try {
    const payload = JSON.parse(atob(token.split('.')[1]))
    // refresh 30 seconds before actual expiry
    return payload.exp * 1000 < Date.now() + 30_000
  } catch {
    return true
  }
}

export default function AuthGuard({ children }) {
  const { accessToken, refreshToken, setTokens, logout, _hydrated } = useAuthStore()
  const [ready, setReady] = useState(false)

  useEffect(() => {
    if (!_hydrated) return

    const init = async () => {
      // No session at all
      if (!refreshToken) {
        setReady(true)
        return
      }

      // Access token still valid — go straight in
      if (accessToken && !isTokenExpired(accessToken)) {
        setReady(true)
        return
      }

      // Access token missing or expired — refresh silently
      try {
        const { data } = await axios.post('/api/auth/refresh', {
          refresh_token: refreshToken,
        })
        setTokens(data.access_token, data.refresh_token)
      } catch {
        logout()
      }
      setReady(true)
    }

    init()
  }, [_hydrated])

  if (!_hydrated || !ready) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 dark:bg-slate-950">
        <div className="w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
      </div>
    )
  }

  if (!accessToken) {
    return <Navigate to="/login" replace />
  }

  return children
}
