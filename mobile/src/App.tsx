import { useState } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './auth/AuthContext'
import Layout from './components/Layout'
import SplashScreen from './components/SplashScreen'
import { Login, Register } from './pages/Auth'
import { Appointments, Book, Home, Records } from './pages/Patient'
import { AdminHome, DentistHome, StaffHome } from './pages/RoleDashboards'

function Protected() {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <div className="spinner" role="status" aria-label="Loading" />
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />
  return <Layout />
}

function RoleHomeDispatch() {
  const { user } = useAuth()
  if (user?.role === 'staff') return <StaffHome />
  if (user?.role === 'dentist') return <DentistHome />
  if (user?.role === 'admin' || user?.role === 'superadmin') return <AdminHome />
  return <Home />
}

function PatientOnly({ children }: { children: React.ReactNode }) {
  const { user } = useAuth()
  if (user && user.role !== 'patient') return <Navigate to="/" replace />
  return <>{children}</>
}

export default function App() {
  const [showSplash, setShowSplash] = useState(true)

  return (
    <>
      {showSplash && <SplashScreen onDone={() => setShowSplash(false)} />}
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route element={<Protected />}>
          <Route index element={<RoleHomeDispatch />} />
          <Route path="appointments" element={<PatientOnly><Appointments /></PatientOnly>} />
          <Route path="book" element={<PatientOnly><Book /></PatientOnly>} />
          <Route path="records" element={<PatientOnly><Records /></PatientOnly>} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  )
}
