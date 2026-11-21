import { useEffect, useState } from 'react'
import { getApiBase } from '../api/client'
import type { ClinicInfo } from '../api/types'

export const CLINIC_OPERATING_HOURS_LABEL = 'Mon–Fri, 8:00 AM – 5:00 PM PHT'
export const CLOSED_HOURS_MESSAGE =
  'Phone reservations are available Monday–Friday, 8:00 AM – 5:00 PM PHT. You can still book online or email us anytime.'

/**
 * Evaluates whether the clinic phone lines are currently open
 * based on Philippine Standard Time (Asia/Manila, UTC+8):
 * Monday–Friday, 08:00–16:59 (8:00 AM to 5:00 PM).
 */
export function isClinicPhoneOpenPHT(date: Date = new Date()): boolean {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'Asia/Manila',
      weekday: 'short',
      hour: 'numeric',
      hour12: false,
    }).formatToParts(date)

    const weekday = parts.find((p) => p.type === 'weekday')?.value ?? ''
    const hourStr = parts.find((p) => p.type === 'hour')?.value ?? '0'
    const hour = Number(hourStr) % 24
    const isWeekday = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'].includes(weekday)
    return isWeekday && hour >= 8 && hour < 17
  } catch {
    const utcMs = date.getTime() + date.getTimezoneOffset() * 60000
    const pht = new Date(utcMs + 8 * 3600000)
    const day = pht.getDay() // 0 = Sun, 6 = Sat
    const hour = pht.getHours()
    return day >= 1 && day <= 5 && hour >= 8 && hour < 17
  }
}

export interface ClinicPhoneStatus {
  isOpen: boolean
  message: string
  operatingHours: string
}

/**
 * Combines server-reported availability (source of truth against clock tampering)
 * with live Asia/Manila time evaluation.
 */
export function getClinicPhoneStatus(clinic?: ClinicInfo): ClinicPhoneStatus {
  const localOpen = isClinicPhoneOpenPHT()
  const serverOpen = typeof clinic?.phone_is_open === 'boolean' ? clinic.phone_is_open : undefined
  // Both server (if known) and PHT clock must agree it is open
  const isOpen = serverOpen !== undefined ? serverOpen && localOpen : localOpen
  const message = isOpen
    ? 'Clinic phone lines are open.'
    : clinic?.phone_status_message || CLOSED_HOURS_MESSAGE

  return {
    isOpen,
    message,
    operatingHours: clinic?.operating_hours || CLINIC_OPERATING_HOURS_LABEL,
  }
}

/**
 * React hook that keeps clinic phone availability synchronized every 60 seconds
 * so the Call button automatically locks at 5:00 PM and unlocks at 8:00 AM PHT.
 */
export function useClinicPhoneStatus(clinic?: ClinicInfo): ClinicPhoneStatus {
  const [status, setStatus] = useState<ClinicPhoneStatus>(() => getClinicPhoneStatus(clinic))

  useEffect(() => {
    setStatus(getClinicPhoneStatus(clinic))
    const timer = window.setInterval(() => {
      setStatus(getClinicPhoneStatus(clinic))
    }, 60_000)
    return () => window.clearInterval(timer)
  }, [clinic?.phone_is_open, clinic?.phone_status_message, clinic?.operating_hours])

  return status
}

/**
 * Verifies against /api/contact/phone-check/ before launching the native dialer.
 * Returns { allowed, message }.
 */
export async function verifyAndInitiateClinicCall(phone: string): Promise<{ allowed: boolean; message?: string }> {
  try {
    const base = getApiBase().replace(/\/+$/, '')
    const resp = await fetch(`${base}/api/contact/phone-check/`, {
      method: 'GET',
      credentials: 'include',
    })
    if (resp.ok) {
      const data = await resp.json()
      if (!data.available) {
        return { allowed: false, message: data.message || CLOSED_HOURS_MESSAGE }
      }
      window.location.href = `tel:${phone}`
      return { allowed: true }
    }
  } catch {
    // Graceful fallback to PHT helper when offline
  }

  if (!isClinicPhoneOpenPHT()) {
    return { allowed: false, message: CLOSED_HOURS_MESSAGE }
  }
  window.location.href = `tel:${phone}`
  return { allowed: true }
}
