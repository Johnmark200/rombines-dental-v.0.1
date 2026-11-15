import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './auth/AuthContext'
import Layout from './components/Layout'
import { Login, Register } from './pages/Auth'
import { Appointments, Book, Home, Records } from './pages/Patient'

function NotYet() {
  const { user, logout } = useAuth()
  return (
    <div className="auth-wrap">
      <div className="card auth-card">
        <img className="logo" src="/logo.svg" alt="" />
        <h1 style={{ textAlign: 'center' }}>{user?.role} dashboard</h1>
        <div className="alert warn">
          The mobile {user?.role} dashboard has not been built yet. Please use the web portal for now.
        </div>
        <button className="btn block" onClick={() => void logout()}>Sign out</button>
      </div>
    </div>
  )
}

function Protected() {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <div className="spinner" role="status" aria-label="Loading" />
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />
  // Role gate (UI only; Django enforces the real permissions on every request).
  if (user.role !== 'patient') return <NotYet />
  return <Layout />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route element={<Protected />}>
        <Route index element={<Home />} />
        <Route path="appointments" element={<Appointments />} />
        <Route path="book" element={<Book />} />
        <Route path="records" element={<Records />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
