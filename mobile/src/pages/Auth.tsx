import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { ApiError, getApiBase, setApiBase } from '../api/client'

export function Login() {
  const { user, login } = useAuth()
  const nav = useNavigate()
  const loc = useLocation() as { state?: { from?: string } }
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [showServerConfig, setShowServerConfig] = useState(false)
  const [serverUrl, setServerUrl] = useState(getApiBase())
  const [savedServerMsg, setSavedServerMsg] = useState('')

  if (user) return <Navigate to="/" replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (!identifier.trim() || !password) return setError('Please enter your email/username and password.')
    setBusy(true)
    try {
      await login(identifier.trim(), password)
      nav(loc.state?.from ?? '/', { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sign in failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-wrap">
      <form className="card auth-card" onSubmit={submit} noValidate>
        <img className="logo" src="/logo.svg" alt="Rombines Dental Clinic" />
        <h1 style={{ textAlign: 'center' }}>Welcome back</h1>
        <p className="muted" style={{ textAlign: 'center' }}>Sign in to your Rombines account</p>
        {error && <div className="alert error" role="alert">{error}</div>}
        <div className="field">
          <label htmlFor="id">Email or username</label>
          <input id="id" autoComplete="username" autoCapitalize="none" value={identifier} onChange={(e) => setIdentifier(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="pw">Password</label>
          <input id="pw" type={show ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          <label style={{ fontWeight: 400, marginTop: '0.4rem' }}>
            <input type="checkbox" style={{ width: 'auto', minHeight: 0, marginRight: 6 }} checked={show} onChange={(e) => setShow(e.target.checked)} />
            Show password
          </label>
        </div>
        <button className="btn block" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
        <p className="muted" style={{ textAlign: 'center', marginTop: '1rem' }}>
          New patient? <Link to="/register">Create an account</Link>
        </p>

        <div style={{ marginTop: '1.25rem', paddingTop: '0.75rem', borderTop: '1px solid var(--border)', textAlign: 'center' }}>
          <button
            type="button"
            className="btn secondary"
            style={{ fontSize: '0.75rem', padding: '0.25rem 0.5rem', width: 'auto' }}
            onClick={() => setShowServerConfig(!showServerConfig)}
          >
            ⚙️ Server URL: {getApiBase() || '(default)'}
          </button>
          {showServerConfig && (
            <div style={{ marginTop: '0.5rem', textAlign: 'left', background: 'var(--surface-sunken)', padding: '0.5rem', borderRadius: 6 }}>
              <label htmlFor="srv-url" style={{ fontSize: '0.75rem' }}>Backend API Base URL:</label>
              <input
                id="srv-url"
                value={serverUrl}
                onChange={(e) => setServerUrl(e.target.value)}
                placeholder="http://10.0.0.64:8000"
                style={{ fontSize: '0.8rem', padding: '0.3rem', marginBottom: '0.4rem' }}
              />
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <button
                  type="button"
                  className="btn"
                  style={{ fontSize: '0.75rem', padding: '0.25rem 0.5rem' }}
                  onClick={() => {
                    setApiBase(serverUrl)
                    setSavedServerMsg('Saved! New requests will use this URL.')
                    setTimeout(() => setSavedServerMsg(''), 3000)
                  }}
                >
                  Save URL
                </button>
                <button
                  type="button"
                  className="btn secondary"
                  style={{ fontSize: '0.75rem', padding: '0.25rem 0.5rem' }}
                  onClick={() => {
                    const fallback = 'http://10.0.0.64:8000'
                    setServerUrl(fallback)
                    setApiBase(fallback)
                    setSavedServerMsg('Reset to Wi-Fi IP (10.0.0.64)!')
                    setTimeout(() => setSavedServerMsg(''), 3000)
                  }}
                >
                  Reset (Wi-Fi)
                </button>
                <button
                  type="button"
                  className="btn secondary"
                  style={{ fontSize: '0.75rem', padding: '0.25rem 0.5rem' }}
                  onClick={() => {
                    const fallback = 'http://127.0.0.1:8000'
                    setServerUrl(fallback)
                    setApiBase(fallback)
                    setSavedServerMsg('Reset to USB/ADB (127.0.0.1)!')
                    setTimeout(() => setSavedServerMsg(''), 3000)
                  }}
                >
                  Reset (USB)
                </button>
              </div>
              {savedServerMsg && <p style={{ fontSize: '0.7rem', color: 'var(--success, green)', marginTop: '0.3rem' }}>{savedServerMsg}</p>}
            </div>
          )}
        </div>
      </form>
    </div>
  )
}

export function Register() {
  const { user, register } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ name: '', email: '', username: '', phone: '', password: '', confirmPassword: '', termsAccepted: false })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})

  if (user) return <Navigate to="/" replace />
  const set = (k: keyof typeof f, v: string | boolean) => setF((p) => ({ ...p, [k]: v }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setErrors({})
    setBusy(true)
    try {
      await register(f)
      nav('/', { replace: true })
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message)
        setErrors(err.fieldErrors ?? {})
      } else setError('Registration failed.')
    } finally {
      setBusy(false)
    }
  }

  const text = (k: 'name' | 'email' | 'username' | 'phone', label: string, type = 'text', auto?: string) => (
    <div className="field">
      <label htmlFor={k}>{label}</label>
      <input id={k} type={type} autoComplete={auto} autoCapitalize="none" value={f[k]} onChange={(e) => set(k, e.target.value)} aria-invalid={!!errors[k]} />
      {errors[k] && <div className="field-error">{errors[k]}</div>}
    </div>
  )

  return (
    <div className="auth-wrap">
      <form className="card auth-card" onSubmit={submit} noValidate>
        <img className="logo" src="/logo.svg" alt="Rombines Dental Clinic" />
        <h1 style={{ textAlign: 'center' }}>Create your account</h1>
        {error && <div className="alert error" role="alert">{error}</div>}
        {text('name', 'Full legal name', 'text', 'name')}
        {text('email', 'Email', 'email', 'email')}
        {text('username', 'Username', 'text', 'username')}
        {text('phone', 'Mobile number (optional)', 'tel', 'tel')}
        <div className="field">
          <label htmlFor="password">Password (min. 8 characters)</label>
          <input id="password" type="password" autoComplete="new-password" value={f.password} onChange={(e) => set('password', e.target.value)} />
          {errors.password && <div className="field-error">{errors.password}</div>}
        </div>
        <div className="field">
          <label htmlFor="cpw">Confirm password</label>
          <input id="cpw" type="password" autoComplete="new-password" value={f.confirmPassword} onChange={(e) => set('confirmPassword', e.target.value)} />
          {errors.confirmPassword && <div className="field-error">{errors.confirmPassword}</div>}
        </div>
        <div className="field">
          <label style={{ fontWeight: 400 }}>
            <input type="checkbox" style={{ width: 'auto', minHeight: 0, marginRight: 6 }} checked={f.termsAccepted} onChange={(e) => set('termsAccepted', e.target.checked)} />
            I agree to the Terms of Service and Privacy Policy
          </label>
          {errors.terms && <div className="field-error">{errors.terms}</div>}
        </div>
        <button className="btn block" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</button>
        <p className="muted" style={{ textAlign: 'center', marginTop: '1rem' }}>
          Already registered? <Link to="/login">Sign in</Link>
        </p>
      </form>
    </div>
  )
}
