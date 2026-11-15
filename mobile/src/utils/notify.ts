/**
 * Pleasant Web Audio API synthesized clinic chime and vibration alert
 * Zero external asset dependencies - works completely offline.
 */
export function playCallingChime() {
  try {
    const AudioContextClass = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    if (!AudioContextClass) return
    const ctx = new AudioContextClass()

    const playTone = (freq: number, startTime: number, duration: number) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()

      osc.type = 'sine'
      osc.frequency.setValueAtTime(freq, startTime)

      gain.gain.setValueAtTime(0, startTime)
      gain.gain.linearRampToValueAtTime(0.3, startTime + 0.05)
      gain.gain.exponentialRampToValueAtTime(0.001, startTime + duration)

      osc.connect(gain)
      gain.connect(ctx.destination)

      osc.start(startTime)
      osc.stop(startTime + duration)
    }

    const now = ctx.currentTime
    // Pleasant two-tone chime (D5 -> A5)
    playTone(587.33, now, 0.45)
    playTone(880.00, now + 0.35, 0.75)

    // Trigger device vibration if supported (e.g. Android phone)
    if (typeof navigator !== 'undefined' && 'vibrate' in navigator) {
      navigator.vibrate([250, 100, 250, 100, 400])
    }
  } catch {
    // Ignore audio autoplay restrictions if user has not interacted yet
  }
}

/**
 * Request and display browser/system notification when permitted
 */
export function triggerSystemNotification(title: string, body: string) {
  try {
    if (typeof window !== 'undefined' && 'Notification' in window) {
      if (Notification.permission === 'granted') {
        new Notification(title, {
          body,
          icon: '/icons/icon-192x192.png',
          badge: '/icons/icon-192x192.png',
        })
      } else if (Notification.permission === 'default') {
        Notification.requestPermission().then((perm) => {
          if (perm === 'granted') {
            new Notification(title, {
              body,
              icon: '/icons/icon-192x192.png',
            })
          }
        })
      }
    }
  } catch {
    // Graceful fallback
  }
}
