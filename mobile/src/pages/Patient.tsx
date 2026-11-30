import { useState, useRef, useEffect, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import type { Appointment, ClinicInfo, DentalRecord } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import QrModal from '../components/QrModal'
import { useOnline, usePatientFeed } from '../hooks'
import { playCallingChime, triggerSystemNotification } from '../utils/notify'
import { useClinicPhoneStatus, verifyAndInitiateClinicCall } from '../utils/clinicHours'

const CANCELLABLE = ['PENDING', 'VERIFIED', 'CONFIRMED']

function Spinner() { return <div className="spinner" role="status" aria-label="Loading" /> }

function QuickCallClinicTile({ clinic }: { clinic?: ClinicInfo }) {
  const { isOpen, loading, clinicPhone, message } = useClinicPhoneStatus(clinic)
  const phone = clinic?.phone || clinicPhone || '09654851397'
  const handleCall = async () => {
    if (!isOpen || loading) return
    await verifyAndInitiateClinicCall(phone)
  }
  return (
    <button
      type="button"
      onClick={handleCall}
      disabled={!isOpen || loading}
      aria-disabled={!isOpen || loading}
      className="quick-tile-modern"
      style={{
        textAlign: 'left',
        border: 'none',
        ...(!isOpen || loading ? { opacity: 0.52, cursor: 'not-allowed', filter: 'grayscale(0.35)' } : { cursor: 'pointer' }),
      }}
      title={isOpen ? `Call Front Desk: ${phone}` : message}
    >
      <span className="tile-icon-badge tone-coral">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.361 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0 1 22 16.92z"/></svg>
      </span>
      <span className="tile-title">{isOpen ? 'Call Clinic' : 'Calls Closed'}</span>
      <span className="tile-sub">{isOpen ? phone : 'Outside hours'}</span>
    </button>
  )
}

export function ClinicContactCard({ clinic }: { clinic?: ClinicInfo }) {
  const phone = clinic?.phone || '09654851397'
  const email = clinic?.email || 'rombines.dental.clinic.bayawan@gmail.com'
  const address = clinic?.address || 'National Highway Tinago, Bayawan City'
  const { isOpen, message, operatingHours, nextOpeningDisplay, loading, networkError, refresh } = useClinicPhoneStatus(clinic)
  const [calling, setCalling] = useState(false)
  const [callNotice, setCallNotice] = useState<string | null>(null)

  const handleCall = async () => {
    if (!isOpen || calling || loading) return
    setCallNotice(null)
    setCalling(true)
    try {
      const res = await verifyAndInitiateClinicCall(phone)
      if (!res.allowed && res.message) {
        setCallNotice(res.message)
      }
    } finally {
      setCalling(false)
    }
  }

  return (
    <div className="clinic-contact-card">
      <div className="contact-header">
        <span style={{ fontSize: '1.6rem' }}>🏥</span>
        <div style={{ flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <h3 style={{ margin: 0 }}>Rombines Dental Clinic</h3>
            <span
              style={{
                fontSize: '0.7rem',
                fontWeight: 700,
                padding: '0.15rem 0.55rem',
                borderRadius: 999,
                background: isOpen ? '#e7f4ed' : '#fff0ee',
                color: isOpen ? '#26745d' : '#af493f',
              }}
            >
              {isOpen ? 'Open Now' : 'Closed'}
            </span>
          </div>
          <p className="muted" style={{ margin: '0.15rem 0 0', fontSize: '0.82rem' }}>
            Front Desk &amp; Patient Support · {operatingHours}
          </p>
        </div>
      </div>

      <div className="contact-grid">
        <button
          type="button"
          className="btn-contact phone"
          disabled={!isOpen || calling || loading}
          aria-disabled={!isOpen || calling || loading}
          onClick={handleCall}
          style={
            !isOpen
              ? { opacity: 0.55, cursor: 'not-allowed', filter: 'grayscale(0.35)', border: 'none' }
              : { cursor: 'pointer', border: 'none' }
          }
        >
          <span>📞</span>{' '}
          {loading
            ? 'Checking hours…'
            : calling
              ? 'Connecting…'
              : isOpen
                ? `Call Front Desk: ${phone}`
                : `Call Unavailable (${phone})`}
        </button>
        <a href={`mailto:${email}?subject=Patient%20Inquiry%20-%20Rombines%20Dental`} className="btn-contact email">
          <span>✉️</span> Email Clinic
        </a>
      </div>

      {(!isOpen || callNotice) && (
        <div
          role="status"
          style={{
            marginTop: '0.65rem',
            padding: '0.65rem 0.85rem',
            borderRadius: 10,
            background: '#fdf5ea',
            border: '1px solid #f0d7b5',
            color: '#7c4d12',
            fontSize: '0.8rem',
            lineHeight: 1.45,
          }}
        >
          <div>{callNotice || message}</div>
          {nextOpeningDisplay && !networkError && (
            <div style={{ marginTop: '0.25rem', fontWeight: 600 }}>
              Next scheduled opening: {nextOpeningDisplay}
            </div>
          )}
          <div style={{ marginTop: '0.4rem', display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
            {networkError && (
              <button
                type="button"
                className="btn sm secondary"
                onClick={() => { setCallNotice(null); void refresh() }}
              >
                Retry
              </button>
            )}
            <Link to="/book" style={{ fontWeight: 700, color: 'var(--secondary)', textDecoration: 'underline' }}>
              Book an appointment online anytime →
            </Link>
          </div>
        </div>
      )}

      <div className="clinic-address-row">
        <span>📍</span>
        <span>{address}</span>
      </div>
    </div>
  )
}

function ApptCard({
  a,
  clinic,
  onQr,
  onCancel,
  canAct,
}: {
  a: Appointment
  clinic?: ClinicInfo
  onQr: (a: Appointment) => void
  onCancel: (a: Appointment) => void
  canAct: boolean
}) {
  const isNoShow = a.status === 'NO_SHOW'
  const isServing = a.status === 'SERVING'
  const phone = clinic?.phone || '09654851397'
  const { isOpen } = useClinicPhoneStatus(clinic)
  const [calling, setCalling] = useState(false)

  const handleRescheduleCall = async () => {
    if (!isOpen || calling) return
    setCalling(true)
    try {
      await verifyAndInitiateClinicCall(phone)
    } finally {
      setCalling(false)
    }
  }

  return (
    <div className={`card ${isNoShow ? 'is-no-show' : ''}`}>
      <div className="row between">
        <h3 style={{ margin: 0 }}>{a.service}</h3>
        {isNoShow ? (
          <span className="badge NO_SHOW">⚠️ No Show</span>
        ) : isServing ? (
          <span className="badge SERVING">🔔 Now Serving</span>
        ) : (
          <span className={`badge ${a.status}`}>{a.status_display}</span>
        )}
      </div>

      {isNoShow && (
        <div className="no-show-notice">
          <span>⚠️</span>
          <span>
            Marked as <strong>No Show</strong> by clinic staff.{' '}
            {isOpen
              ? 'Please call our front desk to reschedule your consultation.'
              : 'Phone lines are currently closed (Mon–Fri, 8:00 AM – 5:00 PM PHT). Please book a new appointment online.'}
          </span>
        </div>
      )}

      <p className="muted" style={{ marginTop: '0.45rem', marginBottom: '0.5rem' }}>
        {a.preferred_date_full} · {a.preferred_time || 'Time to be confirmed'}
        <br />
        Dentist: {a.dentist_name}
        <br />
        Ref: <code>{a.ref}</code>
      </p>

      {a.queue_number != null && (
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', background: '#e1efe9', padding: '0.2rem 0.65rem', borderRadius: 'var(--radius-pill)', fontSize: '0.82rem', fontWeight: 700, color: 'var(--secondary)', marginBottom: '0.5rem' }}>
          <span>🎫</span> Queue Ticket Number {String(a.queue_number).padStart(2, '0')}
        </div>
      )}

      {a.is_checked_in && a.checkin_message && !isNoShow && (
        <div className="alert success">{a.checkin_message}</div>
      )}

      <div className="row" style={{ marginTop: '0.4rem' }}>
        {a.qr_token && !a.is_past && !isNoShow && (
          <button className="btn sm secondary" onClick={() => onQr(a)}>Show QR</button>
        )}
        {CANCELLABLE.includes(a.status) && (
          <button className="btn sm danger" disabled={!canAct} onClick={() => onCancel(a)}>Cancel</button>
        )}
        {isNoShow && (
          <button
            type="button"
            className="btn sm secondary"
            disabled={!isOpen || calling}
            aria-disabled={!isOpen || calling}
            onClick={handleRescheduleCall}
            style={!isOpen ? { opacity: 0.55, cursor: 'not-allowed' } : undefined}
          >
            📞 {isOpen ? 'Call Front Desk' : 'Call Unavailable (Closed)'}
          </button>
        )}
      </div>
    </div>
  )
}

function useApptActions(refresh: () => Promise<void>) {
  const online = useOnline()
  const [qr, setQr] = useState<Appointment | null>(null)
  const [msg, setMsg] = useState<{ type: 'error' | 'success'; text: string } | null>(null)

  const cancel = async (a: Appointment) => {
    if (!window.confirm(`Cancel your ${a.service} appointment on ${a.preferred_date_display}?`)) return
    setMsg(null)
    try {
      const r = await api<{ message: string }>(`/appointments/${a.id}/status/`, {
        body: { status: 'CANCELLED', cancellation_reason: 'Cancelled by patient via mobile app' },
      })
      setMsg({ type: 'success', text: r.message })
      await refresh()
    } catch (e) {
      setMsg({ type: 'error', text: e instanceof ApiError ? e.message : 'Could not cancel.' })
    }
  }
  return { online, qr, setQr, msg, cancel }
}

export function Home() {
  const { user } = useAuth()
  const { feed, error, loading, refresh } = usePatientFeed()
  const act = useApptActions(refresh)
  const lastCalledRef = useRef<number | null>(null)

  // Find if patient's appointment is being actively called right now
  const callingAppt = feed?.appointments.find(
    (a) => a.is_today && (['SERVING', 'CALLED'].includes(a.status) || (feed.now_serving && a.queue_number === feed.now_serving.queue_number))
  )

  // Trigger audio chime and device alert when called
  useEffect(() => {
    if (callingAppt && callingAppt.id !== lastCalledRef.current) {
      lastCalledRef.current = callingAppt.id
      playCallingChime()
      const qLabel = `Number ${String(callingAppt.queue_number ?? '').padStart(2, '0')}`
      triggerSystemNotification(
        '🔔 Clinic Queue Call: Your Turn!',
        `${qLabel} is now being called for ${callingAppt.service}. Please proceed to the room!`
      )
    }
  }, [callingAppt])

  // Waiting in queue today
  const waitingAppt = feed?.appointments.find(
    (a) => a.is_today && a.queue_number != null && ['CONFIRMED', 'VERIFIED'].includes(a.status)
  )

  // Upcoming or active visits (including any marked as NO_SHOW so user is alerted)
  const activeVisits = feed?.appointments.filter(
    (a) => !a.is_past && !['CANCELLED', 'REJECTED', 'COMPLETED'].includes(a.status)
  ) ?? []

  const firstName = (user?.name || 'Patient').trim().split(/\s+/)[0]

  return (
    <>
      {/* Hero Greeting & Live Stats Banner */}
      <div className="hero-patient-card">
        <div className="row between" style={{ marginBottom: '0.55rem' }}>
          <span className="hero-sync-pill">
            <span className="live-dot" /> Live Clinic Sync
          </span>
          <span style={{ fontSize: '0.76rem', color: 'rgba(255,255,255,0.78)' }}>
            {feed?.today_formatted ?? 'Rombines Dental'}
          </span>
        </div>
        <h1 style={{ color: '#ffffff', margin: '0 0 0.2rem', fontSize: '1.55rem' }}>
          Hello, {firstName}
        </h1>
        <p style={{ color: 'rgba(255,255,255,0.85)', fontSize: '0.88rem', margin: '0 0 1rem' }}>
          Your smile &amp; clinical queue, synchronized in real time.
        </p>

        {feed && (
          <div className="hero-kpi-strip">
            <div className="hero-kpi-item">
              <div className="hero-kpi-val">{feed.stats.today_appointments_count}</div>
              <div className="hero-kpi-lbl">Today</div>
            </div>
            <div className="hero-kpi-item">
              <div className="hero-kpi-val">{feed.stats.upcoming_appointments_count}</div>
              <div className="hero-kpi-lbl">Upcoming</div>
            </div>
            <div className="hero-kpi-item">
              <div className="hero-kpi-val">{feed.stats.pending_appointments}</div>
              <div className="hero-kpi-lbl">Pending</div>
            </div>
            <div className="hero-kpi-item">
              <div className="hero-kpi-val">{feed.stats.records_count}</div>
              <div className="hero-kpi-lbl">Records</div>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="alert error" role="alert">
          {error} <button className="btn sm secondary" onClick={() => void refresh()}>Retry</button>
        </div>
      )}
      {act.msg && <div className={`alert ${act.msg.type}`} role="status">{act.msg.text}</div>}

      {/* Hero Calling Banner when Staff Calls Patient Number */}
      {callingAppt && (
        <div className="queue-calling-hero" role="alert">
          <div className="queue-calling-pill">NOW CALLING YOUR TICKET</div>
          <h2 style={{ color: '#ffffff', margin: '0 0 0.2rem' }}>It&apos;s your turn for {callingAppt.service}!</h2>
          <div className="queue-number-huge">Number {String(callingAppt.queue_number ?? '').padStart(2, '0')}</div>
          <p style={{ margin: 0, opacity: 0.95, fontSize: '0.92rem' }}>
            Dr. <strong>{callingAppt.dentist_name}</strong> is calling you to the treatment room. Please proceed to the dental chair now.
          </p>
        </div>
      )}

      {/* Live Queue Status Card if Waiting */}
      {waitingAppt && !callingAppt && (
        <div className="queue-live-card">
          <div className="row between" style={{ marginBottom: '0.4rem' }}>
            <span className="queue-live-tag"><span className="live-dot" /> Live Queue Status</span>
            <span className="muted" style={{ fontSize: '0.78rem' }}>Auto-updating</span>
          </div>
          <div className="row between">
            <div>
              <div className="muted" style={{ fontSize: '0.8rem' }}>Your Queue Ticket</div>
              <div style={{ fontSize: '1.9rem', fontWeight: 800, color: 'var(--primary)', lineHeight: 1.1 }}>
                Number {String(waitingAppt.queue_number ?? '').padStart(2, '0')}
              </div>
            </div>
            {feed?.now_serving ? (
              <div style={{ textAlign: 'right' }}>
                <div className="muted" style={{ fontSize: '0.8rem' }}>Now Calling</div>
                <div style={{ fontSize: '1.9rem', fontWeight: 800, color: 'var(--secondary)', lineHeight: 1.1 }}>
                  Number {String(feed.now_serving.queue_number ?? '').padStart(2, '0')}
                </div>
              </div>
            ) : (
              <div style={{ textAlign: 'right' }}>
                <div className="muted" style={{ fontSize: '0.8rem' }}>Clinic Queue</div>
                <div style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--muted)', marginTop: '0.3rem' }}>Preparing…</div>
              </div>
            )}
          </div>
          {feed?.now_serving && waitingAppt.queue_number && (
            <p className="muted" style={{ marginTop: '0.65rem', marginBottom: 0, fontSize: '0.84rem' }}>
              {waitingAppt.queue_number > feed.now_serving.queue_number
                ? `${waitingAppt.queue_number - feed.now_serving.queue_number} patient(s) ahead of you in line.`
                : waitingAppt.queue_number === feed.now_serving.queue_number
                ? 'Your number is currently being called!'
                : 'Your consultation is up next.'}
            </p>
          )}
        </div>
      )}

      {/* Quick Action Tiles with Vector Icon Badges */}
      <div className="quick-grid">
        <Link to="/book" className="quick-tile-modern">
          <span className="tile-icon-badge tone-blue">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
          </span>
          <span className="tile-title">Book Visit</span>
          <span className="tile-sub">Schedule online</span>
        </Link>
        <Link to="/appointments" className="quick-tile-modern">
          <span className="tile-icon-badge tone-teal">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>
          </span>
          <span className="tile-title">My Visits</span>
          <span className="tile-sub">QR &amp; status</span>
        </Link>
        <Link to="/records" className="quick-tile-modern">
          <span className="tile-icon-badge tone-amber">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>
          </span>
          <span className="tile-title">Records</span>
          <span className="tile-sub">Treatment notes</span>
        </Link>
        <QuickCallClinicTile clinic={feed?.clinic} />
      </div>

      {loading && !feed ? (
        <div className="card skeleton-card" aria-busy="true" />
      ) : (
        feed && (
          <>
            <div className="row between" style={{ marginTop: '0.5rem', marginBottom: '0.5rem' }}>
              <h2>Active &amp; Upcoming Visits</h2>
              <Link className="btn sm" to="/book">Book New</Link>
            </div>

            {activeVisits.length === 0 ? (
              <div className="card empty-state-modern">
                <div className="tile-icon-badge tone-teal" style={{ margin: '0 auto 0.65rem' }}>
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
                </div>
                <strong style={{ color: 'var(--primary)' }}>No active visits scheduled</strong>
                <p className="muted" style={{ fontSize: '0.86rem', margin: '0.25rem 0 0.85rem' }}>
                  Ready for your next checkup or cleaning? Request a slot in seconds.
                </p>
                <Link className="btn sm" to="/book">Request an Appointment</Link>
              </div>
            ) : (
              activeVisits.slice(0, 3).map((a) => (
                <ApptCard key={a.id} a={a} clinic={feed?.clinic} onQr={act.setQr} onCancel={act.cancel} canAct={act.online} />
              ))
            )}

            {/* Dental Wellness Tip Card */}
            <div className="card" style={{ background: 'linear-gradient(135deg, #f0f9f6 0%, #fffdf8 100%)', borderColor: '#cde3db' }}>
              <div className="row" style={{ gap: '0.65rem', alignItems: 'flex-start' }}>
                <span className="tile-icon-badge tone-teal" style={{ width: 36, height: 36 }}>
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/></svg>
                </span>
                <div>
                  <strong style={{ fontSize: '0.92rem', color: 'var(--primary)' }}>Daily Care Reminder</strong>
                  <p className="muted" style={{ fontSize: '0.84rem', margin: '0.2rem 0 0' }}>
                    Arrive 10–15 minutes before your confirmed window and present your digital QR ticket at the front desk.
                  </p>
                </div>
              </div>
            </div>

            {/* Interactive Clinic Contact Section */}
            <ClinicContactCard clinic={feed.clinic} />
          </>
        )
      )}

      {act.qr && <QrModal appt={act.qr} onClose={() => act.setQr(null)} />}
    </>
  )
}

export function Appointments() {
  const { feed, error, loading, refresh } = usePatientFeed()
  const act = useApptActions(refresh)
  return (
    <>
      <div className="row between" style={{ marginBottom: '0.5rem' }}>
        <h1>My visits</h1>
        <Link className="btn sm" to="/book">Book New</Link>
      </div>
      {error && (
        <div className="alert error" role="alert">
          {error} <button className="btn sm secondary" onClick={() => void refresh()}>Retry</button>
        </div>
      )}
      {act.msg && <div className={`alert ${act.msg.type}`} role="status">{act.msg.text}</div>}
      {loading && !feed ? (
        <Spinner />
      ) : (
        feed && (
          feed.appointments.length === 0 ? (
            <div className="card empty">You have no appointments yet.</div>
          ) : (
            <>
              {[...feed.appointments].reverse().map((a) => (
                <ApptCard key={a.id} a={a} clinic={feed?.clinic} onQr={act.setQr} onCancel={act.cancel} canAct={act.online} />
              ))}
              <ClinicContactCard clinic={feed.clinic} />
            </>
          )
        )
      )}
      {act.qr && <QrModal appt={act.qr} onClose={() => act.setQr(null)} />}
    </>
  )
}

const SERVICES = [
  'Preventive care & Routine checkup',
  'Restorative dentistry (Fillings/Crowns)',
  'Cosmetic consultation',
  'General inquiry',
]
const TIMES = [
  'Morning (9:00 AM - 12:00 PM)',
  'Afternoon (1:00 PM - 5:00 PM)',
  'Any available time',
]

export function Book() {
  const nav = useNavigate()
  const online = useOnline()
  const today = new Date()
  const min = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
  const [service, setService] = useState(SERVICES[0])
  const [date, setDate] = useState('')
  const [time, setTime] = useState(TIMES[0])
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState<string | null>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (!date) return setError('Please choose a preferred date.')
    if (new Date(date + 'T00:00').getDay() === 0) {
      return setError('The clinic is closed on Sundays. Please choose Monday to Saturday.')
    }
    setBusy(true)
    try {
      const r = await api<{ message: string }>('/appointments/create/', {
        body: { service, preferredDate: date, preferredTime: time, message: notes },
      })
      setDone(r.message)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not submit your request.')
    } finally {
      setBusy(false)
    }
  }

  if (done) {
    return (
      <div className="card">
        <h2>Request received</h2>
        <div className="alert success" role="status">{done}</div>
        <button className="btn block" onClick={() => nav('/appointments')}>View my visits</button>
      </div>
    )
  }

  return (
    <form className="card" onSubmit={submit} noValidate>
      <h1>Request an appointment</h1>
      {!online && <div className="alert warn">You are offline. Reconnect to submit.</div>}
      {error && <div className="alert error" role="alert">{error}</div>}
      <div className="field">
        <label htmlFor="svc">Service</label>
        <select id="svc" value={service} onChange={(e) => setService(e.target.value)}>
          {SERVICES.map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="dt">Preferred date</label>
        <input id="dt" type="date" min={min} value={date} onChange={(e) => setDate(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="tm">Preferred time</label>
        <select id="tm" value={time} onChange={(e) => setTime(e.target.value)}>
          {TIMES.map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="nt">Notes (optional)</label>
        <textarea id="nt" rows={3} maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </div>
      <button className="btn block" disabled={busy || !online}>{busy ? 'Submitting…' : 'Submit request'}</button>
    </form>
  )
}

export function Records() {
  const [records, setRecords] = useState<DentalRecord[] | null>(null)
  const [error, setError] = useState('')
  const load = () => {
    setError('')
    api<{ records: DentalRecord[] }>('/api/v1/records/')
      .then((r) => setRecords(r.records))
      .catch((e) => setError(e instanceof Error ? e.message : 'Could not load records.'))
  }
  useEffect(load, [])
  return (
    <>
      <h1>Dental records</h1>
      {error && (
        <div className="alert error" role="alert">
          {error} <button className="btn sm secondary" onClick={load}>Retry</button>
        </div>
      )}
      {!records && !error && <Spinner />}
      {records && records.length === 0 && <div className="card empty">No dental records have been shared with you yet.</div>}
      {records?.map((r) => (
        <div className="card" key={r.id}>
          <div className="row between">
            <h3>{r.title}</h3>
            <span className={`badge ${r.status}`}>{r.status_display}</span>
          </div>
          <p className="muted">
            {r.record_type_display} · {new Date(r.created_at).toLocaleDateString()} · Dr. {r.dentist_name}
            {r.tooth_number ? ` · Tooth ${r.tooth_number}` : ''}
          </p>
          <p style={{ whiteSpace: 'pre-wrap' }}>{r.clinical_notes}</p>
          {r.treatment_plan && (
            <>
              <strong>Treatment plan</strong>
              <p style={{ whiteSpace: 'pre-wrap' }}>{r.treatment_plan}</p>
            </>
          )}
        </div>
      ))}
    </>
  )
}
