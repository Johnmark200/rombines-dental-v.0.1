import { useEffect, useRef } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { useOnline } from '../hooks'
import PwaPrompt from './PwaPrompt'

const ITEMS = [
  { to: '/', label: 'Home', ico: '🏠', end: true },
  { to: '/appointments', label: 'Visits', ico: '📅' },
  { to: '/book', label: 'Book', ico: '➕' },
  { to: '/records', label: 'Records', ico: '🦷' },
]

export default function Layout() {
  const { user, logout } = useAuth()
  const online = useOnline()
  const nav = useNavigate()
  const heading = useRef<HTMLDivElement>(null)
  useEffect(() => heading.current?.focus(), [])

  const signOut = async () => {
    await logout()
    nav('/login', { replace: true })
  }

  return (
    <>
      {!online && <div className="offline-banner" role="status">You are offline. Changes cannot be saved until you reconnect.</div>}
      <div className="shell">
        <aside className="sidebar" aria-label="Main navigation">
          <div className="brand"><img src="/logo.svg" alt="" />Rombines</div>
          {ITEMS.map((i) => (
            <NavLink key={i.to} to={i.to} end={i.end} className={({ isActive }) => `navlink${isActive ? ' active' : ''}`}>
              <span aria-hidden>{i.ico}</span>{i.label}
            </NavLink>
          ))}
          <div style={{ flex: 1 }} />
          <div className="muted" style={{ color: '#cfe0e6', padding: '0 0.8rem' }}>{user?.name}</div>
          <button className="navlink" onClick={signOut}><span aria-hidden>🚪</span>Sign out</button>
        </aside>
        <main className="main" id="main" tabIndex={-1} ref={heading}>
          <PwaPrompt />
          <header className="mobile-topbar" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0.6rem 0', marginBottom: '1rem', borderBottom: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
              <img src="/logo.svg" alt="Rombines" style={{ width: 34, height: 34 }} />
              <div>
                <div style={{ fontFamily: 'var(--font-serif)', fontWeight: 800, fontSize: '1.05rem', color: 'var(--primary)', lineHeight: 1.1 }}>Rombines Dental</div>
                <div style={{ fontSize: '0.72rem', color: 'var(--secondary)', fontWeight: 600 }}>Clinic Care & Queue</div>
              </div>
            </div>
            <a
              href="tel:09654851397"
              className="btn sm"
              style={{ padding: '0.3rem 0.75rem', fontSize: '0.8rem', gap: '0.35rem', textDecoration: 'none' }}
              title="Call Clinic"
            >
              <span>📞</span> Call
            </a>
          </header>
          <Outlet />
        </main>
      </div>
      <nav className="bottomnav" aria-label="Main navigation">
        {ITEMS.map((i) => (
          <NavLink key={i.to} to={i.to} end={i.end} className={({ isActive }) => (isActive ? 'active' : '')}>
            <span className="ico" aria-hidden>{i.ico}</span>{i.label}
          </NavLink>
        ))}
        <button onClick={signOut}><span className="ico" aria-hidden>🚪</span>Sign out</button>
      </nav>
    </>
  )
}
