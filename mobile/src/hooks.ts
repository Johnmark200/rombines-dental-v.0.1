import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from './api/client'
import type { PatientFeed } from './api/types'

export function useOnline() {
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const on = () => setOnline(true)
    const off = () => setOnline(false)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    return () => {
      window.removeEventListener('online', on)
      window.removeEventListener('offline', off)
    }
  }, [])
  return online
}

/**
 * Polls the existing patient-live-updates endpoint. Pauses while the tab is hidden and
 * refreshes immediately when it becomes visible or the network returns.
 */
export function usePatientFeed(intervalMs = 15000) {
  const [feed, setFeed] = useState<PatientFeed | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const timer = useRef<number | undefined>(undefined)

  const refresh = useCallback(async () => {
    try {
      setFeed(await api<PatientFeed>('/appointments/api/patient-live-updates/'))
      setError(null)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return // auth context handles sign-out
      setError(e instanceof Error ? e.message : 'Could not load your appointments.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const start = () => {
      window.clearInterval(timer.current)
      void refresh()
      timer.current = window.setInterval(() => void refresh(), intervalMs)
    }
    const onVis = () => (document.hidden ? window.clearInterval(timer.current) : start())
    start()
    document.addEventListener('visibilitychange', onVis)
    window.addEventListener('online', start)
    return () => {
      window.clearInterval(timer.current)
      document.removeEventListener('visibilitychange', onVis)
      window.removeEventListener('online', start)
    }
  }, [refresh, intervalMs])

  return { feed, error, loading, refresh }
}
