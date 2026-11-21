export type Role = 'patient' | 'staff' | 'dentist' | 'admin' | 'superadmin'

export interface User {
  id: number
  email: string
  username: string
  name: string
  role: Role
  dashboard: Role
  phone: string
  avatar_url: string
  is_on_duty: boolean | null
}

export interface TokenResponse {
  status: 'ok'
  message: string
  token: string
  user: User
}

/** Shape returned by GET /appointments/api/patient-live-updates/ */
export interface Appointment {
  id: number
  ref: string
  service: string
  preferred_date: string
  preferred_date_display: string
  preferred_date_full: string
  preferred_time: string
  status: string
  status_display: string
  queue_number: number | null
  qr_token: string | null
  dentist_name: string
  notes: string
  verification_time_display: string | null
  confirmed_at: string | null
  is_today: boolean
  is_upcoming: boolean
  is_past: boolean
  is_checked_in: boolean
  checkin_message: string
}

export interface NowServing {
  id: number
  queue_number: number
  dentist_name: string
  service: string
}

export interface ClinicInfo {
  name: string
  phone: string
  mobile: string
  email: string
  address: string
  phone_is_open?: boolean
  phone_status_message?: string
  operating_hours?: string
}

export interface PatientFeed {
  status: 'ok'
  today: string
  today_formatted: string
  stats: {
    confirmed_appointments: number
    pending_appointments: number
    records_count: number
    today_appointments_count: number
    upcoming_appointments_count: number
    past_appointments_count: number
  }
  now_serving?: NowServing | null
  clinic?: ClinicInfo
  appointments: Appointment[]
}

export interface DentalRecord {
  id: number
  title: string
  record_type_display: string
  status: string
  status_display: string
  tooth_number: string
  clinical_notes: string
  treatment_plan: string
  dentist_name: string
  created_at: string
}
