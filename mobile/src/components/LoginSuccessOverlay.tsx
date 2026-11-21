import { useEffect } from 'react'
import BrandLogo from './BrandLogo'

export default function LoginSuccessOverlay({
  userName,
  roleLabel,
  onComplete,
}: {
  userName: string
  roleLabel: string
  onComplete: () => void
}) {
  useEffect(() => {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const delay = reduced ? 300 : 1150
    const t = setTimeout(() => onComplete(), delay)
    return () => clearTimeout(t)
  }, [onComplete])

  const firstName = (userName || 'Patient').trim().split(/\s+/)[0]

  return (
    <div className="login-success-overlay" role="status" aria-live="polite">
      <div className="login-success-card">
        <div style={{ marginBottom: '0.85rem' }}>
          <BrandLogo variant="symbol" size={44} />
        </div>
        <svg className="success-check-svg" viewBox="0 0 64 64" aria-hidden="true">
          <circle className="success-check-circle" cx="32" cy="32" r="28" fill="none" stroke="#16A34A" strokeWidth="4" />
          <path className="success-check-tick" fill="none" stroke="#16A34A" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" d="M20 33l8 8 16-17" />
        </svg>
        <h2 style={{ marginTop: '0.75rem', marginBottom: '0.25rem', color: 'var(--primary)' }}>
          Login Successful!
        </h2>
        <p style={{ fontSize: '1.05rem', fontWeight: 600, color: 'var(--secondary)', marginBottom: '0.25rem' }}>
          Welcome back, {firstName}!
        </p>
        <p className="muted" style={{ fontSize: '0.82rem', margin: 0 }}>
          Opening your {roleLabel} portal…
        </p>
      </div>
    </div>
  )
}
