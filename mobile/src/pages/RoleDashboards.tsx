import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'

interface QueueTicket {
  id: number
  ref: string
  queue_number: number
  queue_number_str: string
  patient: string
  service: string
  dentist: string
  status: string
  status_display: string
}

interface QueueTodayResponse {
  status: string
  queue_date?: string
  queue: QueueTicket[]
  waiting_count: number
  completed_count: number
  serving: QueueTicket | null
  next_waiting: QueueTicket | null
}

interface DentistLiveResponse {
  status: string
  assigned_appointments: Array<{
    id: number
    ref: string
    queue_number: number | null
    queue_number_str: string
    patient_name: string
    service: string
    preferred_date: string
    preferred_time: string
    status: string
    status_display: string
  }>
  unassigned_count: number
  assigned_count: number
  next_waiting: QueueTicket | null
}

function formatQueue(numOrStr: string | number | null | undefined): string {
  if (numOrStr == null || numOrStr === '') return '--'
  const raw = String(numOrStr).trim()
  if (/^Number\s+\d{2,}$/i.test(raw)) return raw
  const digits = raw.replace(/\D/g, '')
  return digits ? `Number ${String(parseInt(digits, 10)).padStart(2, '0')}` : raw
}

export function StaffHome() {
  const { user } = useAuth()
  const [data, setData] = useState<QueueTodayResponse | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [msg, setMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  const load = useCallback(async () => {
    try {
      const res = await api<QueueTodayResponse>('/appointments/queue/today/')
      setData(res)
    } catch {
      /* handled softly on poll */
    }
  }, [])

  useEffect(() => {
    void load()
    const id = setInterval(() => void load(), 3000)
    return () => clearInterval(id)
  }, [load])

  const updateStatus = async (apptId: number, status: string) => {
    setBusyId(apptId)
    setMsg(null)
    try {
      const res = await api<{ message: string }>(`/appointments/${apptId}/status/`, {
        body: { status },
      })
      setMsg({ type: 'success', text: res.message })
      await load()
    } catch (e) {
      setMsg({ type: 'error', text: e instanceof ApiError ? e.message : 'Update failed.' })
    } finally {
      setBusyId(null)
    }
  }

  return (
    <>
      <div className="row between" style={{ marginBottom: '0.75rem' }}>
        <div>
          <h1 style={{ margin: 0 }}>Front Desk Desk</h1>
          <p className="muted" style={{ margin: 0 }}>Welcome, {user?.name}</p>
        </div>
        <span className="badge CONFIRMED">Live Sync</span>
      </div>

      {msg && <div className={`alert ${msg.type}`}>{msg.text}</div>}

      <div className="grid-stats">
        <div className="card stat">
          <div className="n">{data?.waiting_count ?? '—'}</div>
          <div className="l">Waiting</div>
        </div>
        <div className="card stat">
          <div className="n">{data?.completed_count ?? '—'}</div>
          <div className="l">Completed Today</div>
        </div>
      </div>

      <div className="card" style={{ background: 'var(--primary)', color: '#fff' }}>
        <div style={{ fontSize: '0.78rem', textTransform: 'uppercase', letterSpacing: '0.06em', opacity: 0.85 }}>
          Now Serving / Called
        </div>
        <div style={{ fontFamily: 'var(--font-serif)', fontSize: '1.85rem', fontWeight: 700, margin: '0.2rem 0' }}>
          {data?.serving ? formatQueue(data.serving.queue_number_str || data.serving.queue_number) : 'Awaiting Next Patient'}
        </div>
        {data?.serving && (
          <div style={{ fontSize: '0.9rem', opacity: 0.9 }}>
            {data.serving.patient} &bull; {data.serving.service}
          </div>
        )}
      </div>

      <h2>Active Clinic Queue</h2>
      {!data ? (
        <div className="card skeleton-card" aria-busy="true" />
      ) : data.queue.length === 0 ? (
        <div className="card empty">No active patients in today&apos;s queue.</div>
      ) : (
        data.queue.map((q) => (
          <div className="card" key={q.id}>
            <div className="row between" style={{ marginBottom: '0.4rem' }}>
              <strong style={{ fontSize: '1.1rem', color: 'var(--primary)' }}>
                {formatQueue(q.queue_number_str || q.queue_number)}
              </strong>
              <span className={`badge ${q.status}`}>{q.status_display}</span>
            </div>
            <div style={{ fontWeight: 600 }}>{q.patient}</div>
            <p className="muted" style={{ marginBottom: '0.6rem' }}>{q.service} &bull; {q.dentist}</p>
            <div className="row">
              {q.status !== 'SERVING' && (
                <>
                  <button className="btn sm secondary" disabled={busyId === q.id} onClick={() => void updateStatus(q.id, 'CALLED')}>
                    Call
                  </button>
                  <button className="btn sm" disabled={busyId === q.id} onClick={() => void updateStatus(q.id, 'SERVING')}>
                    Cater
                  </button>
                </>
              )}
              <button className="btn sm" style={{ background: 'var(--secondary)' }} disabled={busyId === q.id} onClick={() => void updateStatus(q.id, 'COMPLETED')}>
                Complete
              </button>
            </div>
          </div>
        ))
      )}
    </>
  )
}

export function DentistHome() {
  const { user } = useAuth()
  const [data, setData] = useState<DentistLiveResponse | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [msg, setMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  const load = useCallback(async () => {
    try {
      const res = await api<DentistLiveResponse>('/appointments/api/dentist-live-updates/')
      setData(res)
    } catch {
      /* handled softly */
    }
  }, [])

  useEffect(() => {
    void load()
    const id = setInterval(() => void load(), 3000)
    return () => clearInterval(id)
  }, [load])

  const updateStatus = async (apptId: number, status: string) => {
    setBusyId(apptId)
    setMsg(null)
    try {
      const res = await api<{ message: string }>(`/appointments/${apptId}/status/`, {
        body: { status },
      })
      setMsg({ type: 'success', text: res.message })
      await load()
    } catch (e) {
      setMsg({ type: 'error', text: e instanceof ApiError ? e.message : 'Update failed.' })
    } finally {
      setBusyId(null)
    }
  }

  return (
    <>
      <div className="row between" style={{ marginBottom: '0.75rem' }}>
        <div>
          <h1 style={{ margin: 0 }}>Dr. {user?.name}</h1>
          <p className="muted" style={{ margin: 0 }}>Clinical Consultation Portal</p>
        </div>
        <span className="badge CONFIRMED">On Duty</span>
      </div>

      {msg && <div className={`alert ${msg.type}`}>{msg.text}</div>}

      <div className="grid-stats">
        <div className="card stat">
          <div className="n">{data?.assigned_count ?? '—'}</div>
          <div className="l">Assigned Active</div>
        </div>
        <div className="card stat">
          <div className="n">{data?.unassigned_count ?? '—'}</div>
          <div className="l">Unassigned Waiting</div>
        </div>
      </div>

      {data?.next_waiting && (
        <div className="card" style={{ borderLeft: '4px solid var(--secondary)' }}>
          <div className="muted" style={{ fontSize: '0.78rem', fontWeight: 700, textTransform: 'uppercase' }}>
            Next Eligible Waiting Patient
          </div>
          <div style={{ fontFamily: 'var(--font-serif)', fontSize: '1.35rem', color: 'var(--primary)', fontWeight: 700 }}>
            {formatQueue(data.next_waiting.queue_number_str || data.next_waiting.queue_number)} &bull; {data.next_waiting.patient}
          </div>
        </div>
      )}

      <h2>My Assigned Consultations</h2>
      {!data ? (
        <div className="card skeleton-card" aria-busy="true" />
      ) : data.assigned_appointments.length === 0 ? (
        <div className="card empty">No active consultations assigned right now.</div>
      ) : (
        data.assigned_appointments.map((a) => (
          <div className="card" key={a.id}>
            <div className="row between" style={{ marginBottom: '0.35rem' }}>
              <strong style={{ fontSize: '1.05rem', color: 'var(--primary)' }}>
                {formatQueue(a.queue_number_str || a.queue_number)}
              </strong>
              <span className={`badge ${a.status}`}>{a.status_display}</span>
            </div>
            <div style={{ fontWeight: 600 }}>{a.patient_name}</div>
            <p className="muted" style={{ marginBottom: '0.6rem' }}>
              {a.service} &bull; {a.preferred_date} {a.preferred_time}
            </p>
            <div className="row">
              {a.status !== 'SERVING' && (
                <>
                  <button className="btn sm secondary" disabled={busyId === a.id} onClick={() => void updateStatus(a.id, 'CALLED')}>
                    Call
                  </button>
                  <button className="btn sm" disabled={busyId === a.id} onClick={() => void updateStatus(a.id, 'SERVING')}>
                    Cater
                  </button>
                </>
              )}
              <button className="btn sm" style={{ background: 'var(--secondary)' }} disabled={busyId === a.id} onClick={() => void updateStatus(a.id, 'COMPLETED')}>
                Complete
              </button>
            </div>
          </div>
        ))
      )}
    </>
  )
}

export function AdminHome() {
  const { user } = useAuth()
  const [queueData, setQueueData] = useState<QueueTodayResponse | null>(null)

  useEffect(() => {
    api<QueueTodayResponse>('/appointments/queue/today/').then(setQueueData).catch(() => {})
  }, [])

  return (
    <>
      <div className="row between" style={{ marginBottom: '0.75rem' }}>
        <div>
          <h1 style={{ margin: 0 }}>Clinic Oversight</h1>
          <p className="muted" style={{ margin: 0 }}>Signed in as {user?.name} ({user?.role})</p>
        </div>
        <span className="badge CONFIRMED">Authorized</span>
      </div>

      <div className="grid-stats">
        <div className="card stat">
          <div className="n">{queueData?.waiting_count ?? '—'}</div>
          <div className="l">Waiting Today</div>
        </div>
        <div className="card stat">
          <div className="n">{queueData?.completed_count ?? '—'}</div>
          <div className="l">Completed Today</div>
        </div>
      </div>

      <div className="card">
        <h3>Live Queue Summary</h3>
        {queueData?.serving ? (
          <p>
            Currently Serving: <strong>{formatQueue(queueData.serving.queue_number_str || queueData.serving.queue_number)}</strong> — {queueData.serving.patient}
          </p>
        ) : (
          <p className="muted">No patient currently in consultation.</p>
        )}
        <p className="muted" style={{ marginBottom: 0 }}>
          Full user management, SMTP diagnostics, and public landing-page image publishing remain secured in the Admin Web Portal.
        </p>
      </div>
    </>
  )
}
