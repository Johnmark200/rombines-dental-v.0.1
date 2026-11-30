import { useEffect, useRef, type ReactNode } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { useOnline } from '../hooks'
import BrandLogo from './BrandLogo'
import { CalendarIcon, ChartIcon, HomeIcon, LogOutIcon, PhoneIcon, PlusCircleIcon, StethoscopeIcon, ToothIcon } from './Icons'
import PwaPrompt from './PwaPrompt'
import { useClinicPhoneStatus, verifyAndInitiateClinicCall } from '../utils/clinicHours'

function TopbarCallButton() {
  const { isOpen, loading, clinicPhone, message } = useClinicPhoneStatus()
  const handleClick = async () => {
    if (!isOpen || loading) return
    await verifyAndInitiateClinicCall(clinicPhone)
  }
  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={!isOpen || loading}
      aria-disabled={!isOpen || loading}
      className="btn sm"
      style={{
        padding: '0.35rem 0.85rem',
        fontSize: '0.82rem',
        gap: '0.4rem',
        ...(!isOpen || loading ? { opacity: 0.5, cursor: 'not-allowed', filter: 'grayscale(0.35)' } : {}),
      }}
      title={isOpen ? `Call Clinic: ${clinicPhone}` : message}
    >
      <PhoneIcon size={15} />
      <span>{isOpen ? 'Call' : 'Closed'}</span>
    </button>
  )
}

interface NavItem {
  to: string
  label: string
  icon: ReactNode
  end?: boolean
}

function getNavItemsForRole(role?: string): NavItem[] {
  if (role === 'staff') {
    return [{ to: '/', label: 'Desk', icon: <CalendarIcon size={20} />, end: true }]
  }
  if (role === 'dentist') {
    return [{ to: '/', label: 'Consults', icon: <StethoscopeIcon size={20} />, end: true }]
  }
  if (role === 'admin' || role === 'superadmin') {
    return [{ to: '/', label: 'Overview', icon: <ChartIcon size={20} />, end: true }]
  }
  return [
    { to: '/', label: 'Home', icon: <HomeIcon size={20} />, end: true },
    { to: '/appointments', label: 'Visits', icon: <CalendarIcon size={20} /> },
    { to: '/book', label: 'Book', icon: <PlusCircleIcon size={20} /> },
    { to: '/records', label: 'Records', icon: <ToothIcon size={20} /> },
  ]
}

export default function Layout() {
  const { user, logout } = useAuth()
  const online = useOnline()
  const nav = useNavigate()
  const heading = useRef<HTMLDivElement>(null)
  useEffect(() => heading.current?.focus(), [])

  const items = getNavItemsForRole(user?.role)

  const signOut = async () => {
    await logout()
    nav('/login', { replace: true })
  }

  return (
    <>
      {!online && <div className="offline-banner" role="status">You are offline. Changes cannot be saved until you reconnect.</div>}
      <div className="shell">
        <aside className="sidebar" aria-label="Main navigation">
          <div className="brand">
            <BrandLogo variant="monochrome" size={38} />
          </div>
          {items.map((i) => (
            <NavLink key={i.to} to={i.to} end={i.end} className={({ isActive }) => `navlink${isActive ? ' active' : ''}`}>
              {i.icon}
              <span>{i.label}</span>
            </NavLink>
          ))}
          <div style={{ flex: 1 }} />
          <div className="muted" style={{ color: '#cfe0e6', padding: '0 0.8rem', fontSize: '0.82rem' }}>
            {user?.name} ({user?.role})
          </div>
          <button className="navlink" onClick={signOut}>
            <LogOutIcon size={20} />
            <span>Sign out</span>
          </button>
        </aside>
        <main className="main" id="main" tabIndex={-1} ref={heading}>
          <PwaPrompt />
          <header className="mobile-topbar" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0.55rem 0', marginBottom: '1rem', borderBottom: '1px solid var(--border)' }}>
            <BrandLogo variant="full" size={36} />
            <TopbarCallButton />
          </header>
          <Outlet />
        </main>
      </div>
      <nav className="bottomnav" aria-label="Main navigation">
        {items.map((i) => (
          <NavLink key={i.to} to={i.to} end={i.end} className={({ isActive }) => (isActive ? 'active' : '')}>
            <span className="ico" aria-hidden>{i.icon}</span>
            <span>{i.label}</span>
          </NavLink>
        ))}
        <button onClick={signOut}>
          <span className="ico" aria-hidden><LogOutIcon size={20} /></span>
          <span>Sign out</span>
        </button>
      </nav>
    </>
  )
}
