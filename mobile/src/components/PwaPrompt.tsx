import { useEffect, useState } from 'react'

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

export default function PwaPrompt() {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null)
  const [showInstall, setShowInstall] = useState(false)
  const [isInstalled, setIsInstalled] = useState(false)

  useEffect(() => {
    // Check if running in standalone mode (already installed)
    const isStandalone =
      window.matchMedia('(display-mode: standalone)').matches ||
      ('standalone' in navigator && (navigator as unknown as { standalone: boolean }).standalone === true)

    if (isStandalone) {
      setIsInstalled(true)
      return
    }

    const handler = (e: Event) => {
      e.preventDefault()
      setDeferredPrompt(e as BeforeInstallPromptEvent)
      setShowInstall(true)
    }

    window.addEventListener('beforeinstallprompt', handler)

    window.addEventListener('appinstalled', () => {
      setIsInstalled(true)
      setShowInstall(false)
      setDeferredPrompt(null)
    })

    return () => window.removeEventListener('beforeinstallprompt', handler)
  }, [])

  const handleInstallClick = async () => {
    if (!deferredPrompt) return
    await deferredPrompt.prompt()
    const { outcome } = await deferredPrompt.userChoice
    if (outcome === 'accepted') {
      setShowInstall(false)
    }
    setDeferredPrompt(null)
  }

  if (isInstalled || !showInstall) return null

  return (
    <div
      style={{
        background: 'var(--surface)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius-md)',
        padding: '0.75rem 1rem',
        margin: '0.75rem 0',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        boxShadow: 'var(--shadow-sm)',
        gap: '0.75rem',
      }}
      role="region"
      aria-label="Install App"
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
        <img src="/icons/icon-192x192.png" alt="" style={{ width: 36, height: 36, borderRadius: 8 }} />
        <div>
          <strong style={{ fontSize: '0.9rem', color: 'var(--primary)', display: 'block' }}>Install Rombines App</strong>
          <span style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>Fast access directly from your home screen</span>
        </div>
      </div>
      <div style={{ display: 'flex', gap: '0.4rem' }}>
        <button className="btn sm" onClick={handleInstallClick}>Install</button>
        <button
          className="btn sm secondary"
          onClick={() => setShowInstall(false)}
          style={{ padding: '0.35rem 0.5rem' }}
          aria-label="Dismiss install banner"
        >
          ✕
        </button>
      </div>
    </div>
  )
}
