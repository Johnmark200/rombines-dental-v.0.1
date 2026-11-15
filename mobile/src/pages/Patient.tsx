import { useState, useRef, useEffect, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import type { Appointment, ClinicInfo, DentalRecord } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import QrModal from '../components/QrModal'
import { useOnline, usePatientFeed } from '../hooks'
import { playCallingChime, triggerSystemNotification } from '../utils/notify'

const CANCELLABLE = ['PENDING', 'VERIFIED', 'CONFIRMED']

function Spinner() { return <div className="spinner" role="status" aria-label="Loading" /> }

export function ClinicContactCard({ clinic }: { clinic?: ClinicInfo }) {
  const phone = clinic?.phone || '09654851397'
  const email = clinic?.email || 'rombines.dental.clinic.bayawan@gmail.com'
  const address = clinic?.address || 'National Highway Tinago, Bayawan City'

  return (
    <div className="clinic-contact-card">
      <div className="contact-header">
        <span style={{ fontSize: '1.6rem' }}>🏥</span>
        <div>
          <h3>Rombines Dental Clinic</h3>
          <p className="muted" style={{ margin: 0, fontSize: '0.82rem' }}>
            Front Desk & Patient Support · Mon–Sat (8:00 AM – 5:00 PM)
          </p>
        </div>
      </div>
      <div className="contact-grid">
        <a href={`tel:${phone}`} className="btn-contact phone">
          <span>📞</span> Call Front Desk: {phone}
        </a>
        <a href={`mailto:${email}?subject=Patient%20Inquiry%20-%20Rombines%20Dental`} className="btn-contact email">
          <span>✉️</span> Email Clinic
        </a>
      </div>
      <div className="clinic-address-row">
        <span>📍</span>
        <span>{address}</span>
      </div>
    </div>
  )
}

function ApptCard({ a, onQr, onCancel, canAct }: { a: Appointment; onQr: (a: Appointment) => void; onCancel: (a: Appointment) => void; canAct: boolean }) {
  const isNoShow = a.status === 'NO_SHOW'
  const isServing = a.status === 'SERVING'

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
          <span>Marked as <strong>No Show</strong> by clinic staff. Please call our front desk to reschedule your consultation.</span>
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
          <span>🎫</span> Queue Ticket #{a.queue_number}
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
          <a href="tel:09654851397" className="btn sm secondary" style={{ textDecoration: 'none' }}>
            📞 Call Front Desk
          </a>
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
    (a) => a.is_today && (a.status === 'SERVING' || (feed.now_serving && a.queue_number === feed.now_serving.queue_number))
  )

  // Trigger audio chime and device alert when called
  useEffect(() => {
    if (callingAppt && callingAppt.id !== lastCalledRef.current) {
      lastCalledRef.current = callingAppt.id
      playCallingChime()
      triggerSystemNotification(
        '🔔 Clinic Queue Call: Your Turn!',
        `Queue #${callingAppt.queue_number} is now being called for ${callingAppt.service}. Please proceed to the room!`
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

  return (
    <>
      <div className="row between" style={{ marginBottom: '0.4rem' }}>
        <div>
          <h1 style={{ margin: 0 }}>Hello, {user?.name.split(' ')[0]}</h1>
          <p className="muted" style={{ margin: 0, fontSize: '0.85rem' }}>{feed?.today_formatted ?? 'Welcome to Rombines'}</p>
        </div>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', background: 'var(--surface)', border: '1px solid var(--border)', padding: '0.3rem 0.65rem', borderRadius: 'var(--radius-pill)', fontSize: '0.78rem', fontWeight: 600 }}>
          <span className="live-dot" /> Live Clinic Sync
        </div>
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
          <div className="queue-calling-pill">🔔 NOW CALLING YOUR TICKET</div>
          <h2 style={{ color: '#ffffff', margin: '0 0 0.2rem' }}>It's your turn for {callingAppt.service}!</h2>
          <div className="queue-number-huge">#{callingAppt.queue_number}</div>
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
                #{waitingAppt.queue_number}
              </div>
            </div>
            {feed?.now_serving ? (
              <div style={{ textAlign: 'right' }}>
                <div className="muted" style={{ fontSize: '0.8rem' }}>Now Calling</div>
                <div style={{ fontSize: '1.9rem', fontWeight: 800, color: 'var(--secondary)', lineHeight: 1.1 }}>
                  #{feed.now_serving.queue_number}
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
                ? `📌 ${waitingAppt.queue_number - feed.now_serving.queue_number} patient(s) ahead of you in line.`
                : waitingAppt.queue_number === feed.now_serving.queue_number
                ? '🔔 Your number is currently being called!'
                : 'Your consultation is up next.'}
            </p>
          )}
        </div>
      )}

      {/* Quick Action Tiles */}
      <div className="quick-grid">
        <Link to="/book" className="quick-tile">
          <span className="ico">📅</span>
          <span className="label">Book Visit</span>
        </Link>
        <Link to="/appointments" className="quick-tile">
          <span className="ico">📋</span>
          <span className="label">My Visits</span>
        </Link>
        <Link to="/records" className="quick-tile">
          <span className="ico">🦷</span>
          <span className="label">Records</span>
        </Link>
        <a href={`tel:${feed?.clinic?.phone || '09654851397'}`} className="quick-tile">
          <span className="ico">📞</span>
          <span className="label">Call Clinic</span>
        </a>
      </div>

      {loading && !feed ? (
        <Spinner />
      ) : (
        feed && (
          <>
            <div className="grid-stats">
              <div className="card stat"><div className="n">{feed.stats.today_appointments_count}</div><div className="l">Today</div></div>
              <div className="card stat"><div className="n">{feed.stats.upcoming_appointments_count}</div><div className="l">Upcoming</div></div>
              <div className="card stat"><div className="n">{feed.stats.pending_appointments}</div><div className="l">Awaiting confirmation</div></div>
              <div className="card stat"><div className="n">{feed.stats.records_count}</div><div className="l">Dental records</div></div>
            </div>

            <div className="row between" style={{ marginTop: '0.5rem', marginBottom: '0.5rem' }}>
              <h2>Active & Upcoming Visits</h2>
              <Link className="btn sm" to="/book">Book New</Link>
            </div>

            {activeVisits.length === 0 ? (
              <div className="card empty">
                No active visits scheduled. <Link to="/book">Request an appointment</Link>.
              </div>
            ) : (
              activeVisits.slice(0, 3).map((a) => (
                <ApptCard key={a.id} a={a} onQr={act.setQr} onCancel={act.cancel} canAct={act.online} />
              ))
            )}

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
                <ApptCard key={a.id} a={a} onQr={act.setQr} onCancel={act.cancel} canAct={act.online} />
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
