import { useEffect, useRef, useState } from 'react'
import QRCode from 'qrcode'
import type { Appointment } from '../api/types'

/** Renders the appointment's qr_token exactly as the existing portal does (raw token), which staff scan_qr expects. */
export default function QrModal({ appt, onClose }: { appt: Appointment; onClose: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [err, setErr] = useState(false)

  useEffect(() => {
    if (!appt.qr_token || !canvas.current) return
    QRCode.toCanvas(canvas.current, appt.qr_token, { width: 230, margin: 0, errorCorrectionLevel: 'M' }).catch(() => setErr(true))
  }, [appt.qr_token])

  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])

  return (
    <div className="modal-back" onClick={onClose} role="presentation">
      <div className="modal" role="dialog" aria-modal="true" aria-label="Check-in QR code" onClick={(e) => e.stopPropagation()}>
        <h2>Check-in QR</h2>
        <p className="muted">Show this at the clinic front desk. Ref {appt.ref}</p>
        {err ? <div className="alert error">Could not draw the QR code.</div> : <div className="qr-box"><canvas ref={canvas} /></div>}
        {appt.queue_number != null && <p style={{ marginTop: '0.75rem' }}>Queue <strong>Number {String(appt.queue_number).padStart(2, '0')}</strong></p>}
        {appt.is_checked_in && <div className="alert success">{appt.checkin_message || 'Checked in.'}</div>}
        <button className="btn block" onClick={onClose} autoFocus>Close</button>
      </div>
    </div>
  )
}
