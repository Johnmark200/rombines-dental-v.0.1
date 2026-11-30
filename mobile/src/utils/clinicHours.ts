import { useCallback, useEffect, useState } from 'react'
import { getApiBase } from '../api/client'
import type { ClinicInfo } from '../api/types'

export const CLINIC_OPERATING_HOURS_LABEL = 'Mon–Fri, 8:00 AM – 5:00 PM PHT'
export const CLOSED_HOURS_MESSAGE =
  'Clinic calls are currently unavailable. Please contact us during our official operating hours.'
export const NETWORK_UNAVAILABLE_MESSAGE =
  'Unable to verify clinic operating hours right now. Phone calls are temporarily unavailable—please retry.'

export interface ClinicPhoneStatus {
  isOpen: boolean
  phoneCallEnabled: boolean
  status: string
  message: string
  operatingHours: string
  nextOpening: string | null
  nextOpeningDisplay: string | null
  clinicPhone: string
  loading: boolean
  networkError: boolean
  refresh: () => Promise<void>
}

interface AvailabilityApiResponse {
  is_open?: boolean
  phone_call_enabled?: boolean
  status?: string
  message?: string
  operating_hours?: string
  next_opening?: string | null
  next_opening_display?: string | null
  clinic_phone?: string
}

async function fetchServerAvailability(): Promise<AvailabilityApiResponse | null> {
  try {
    const base = getApiBase().replace(/\/+$/, '')
    const resp = await fetch(`${base}/api/clinic/availability/`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    })
    if (!resp.ok) return null
    return (await resp.json()) as AvailabilityApiResponse
  } catch {
    return null
  }
}

/**
 * React hook synchronized with the centralized backend GET /api/clinic/availability/ endpoint.
 * - Never relies on client-side hardcoded business hours.
 * - Fail-closed on network error (disables calls until availability is verified).
 * - Refreshes on mount, app resume/focus/visibilitychange, and every 60 seconds.
 */
export function useClinicPhoneStatus(clinic?: ClinicInfo): ClinicPhoneStatus {
  const defaultPhone = clinic?.phone || '09654851397'
  const defaultHours = clinic?.operating_hours || CLINIC_OPERATING_HOURS_LABEL

  const [state, setState] = useState<Omit<ClinicPhoneStatus, 'refresh'>>({
    isOpen: false,
    phoneCallEnabled: false,
    status: 'loading',
    message: CLOSED_HOURS_MESSAGE,
    operatingHours: defaultHours,
    nextOpening: null,
    nextOpeningDisplay: null,
    clinicPhone: defaultPhone,
    loading: true,
    networkError: false,
  })

  const refresh = useCallback(async () => {
    const data = await fetchServerAvailability()
    if (!data) {
      setState((prev) => ({
        ...prev,
        isOpen: false,
        phoneCallEnabled: false,
        status: 'unavailable',
        message: NETWORK_UNAVAILABLE_MESSAGE,
        loading: false,
        networkError: true,
      }))
      return
    }
    const enabled = Boolean(data.phone_call_enabled ?? data.is_open)
    setState({
      isOpen: enabled,
      phoneCallEnabled: enabled,
      status: data.status || (enabled ? 'open' : 'closed'),
      message: data.message || (enabled ? 'Clinic phone lines are currently open.' : CLOSED_HOURS_MESSAGE),
      operatingHours: data.operating_hours || defaultHours,
      nextOpening: data.next_opening ?? null,
      nextOpeningDisplay: data.next_opening_display ?? null,
      clinicPhone: data.clinic_phone || defaultPhone,
      loading: false,
      networkError: false,
    })
  }, [defaultHours, defaultPhone])

  useEffect(() => {
    void refresh()
    const timer = window.setInterval(() => {
      void refresh()
    }, 60_000)

    const onVisible = () => {
      if (document.visibilityState === 'visible') void refresh()
    }
    const onFocus = () => {
      void refresh()
    }
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('focus', onFocus)

    // Refresh when Capacitor native app resumes from background
    let capHandle: { remove: () => void } | null = null
    import('@capacitor/app')
      .then(({ App }) => App.addListener('appStateChange', ({ isActive }) => {
        if (isActive) void refresh()
      }))
      .then((h) => { capHandle = h })
      .catch(() => {})

    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('focus', onFocus)
      if (capHandle) capHandle.remove()
    }
  }, [refresh])

  return { ...state, refresh }
}

/**
 * Verifies live availability against GET /api/clinic/availability/ right before launching the dialer.
 * Fails closed on network error—never assumes calls are available when offline.
 */
export async function verifyAndInitiateClinicCall(
  phone?: string,
): Promise<{ allowed: boolean; message?: string; nextOpeningDisplay?: string | null }> {
  const data = await fetchServerAvailability()
  if (!data) {
    return { allowed: false, message: NETWORK_UNAVAILABLE_MESSAGE }
  }
  const enabled = Boolean(data.phone_call_enabled ?? data.is_open)
  if (!enabled) {
    return {
      allowed: false,
      message: data.message || CLOSED_HOURS_MESSAGE,
      nextOpeningDisplay: data.next_opening_display ?? null,
    }
  }
  const dialNumber = phone || data.clinic_phone || '09654851397'
  window.location.href = `tel:${dialNumber}`
  return { allowed: true }
}
