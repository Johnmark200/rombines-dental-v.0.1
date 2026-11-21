import { useEffect, useState } from 'react'
import BrandLogo from './BrandLogo'

export default function SplashScreen({ onDone }: { onDone: () => void }) {
  const [fading, setFading] = useState(false)

  useEffect(() => {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const fadeDelay = reduced ? 200 : 850
    const doneDelay = reduced ? 320 : 1150

    const t1 = setTimeout(() => setFading(true), fadeDelay)
    const t2 = setTimeout(() => onDone(), doneDelay)
    return () => {
      clearTimeout(t1)
      clearTimeout(t2)
    }
  }, [onDone])

  return (
    <div className={`splash-screen${fading ? ' is-fading' : ''}`} role="status" aria-label="Loading Rombines Dental Clinic">
      <div className="splash-inner">
        <BrandLogo variant="monochrome" size={76} />
        <p className="splash-tagline">Cloud-Secured Dental Care &amp; Live Queue</p>
        <div className="splash-loader" aria-hidden="true" />
      </div>
    </div>
  )
}
