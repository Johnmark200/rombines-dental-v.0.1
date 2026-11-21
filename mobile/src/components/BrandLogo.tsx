interface BrandLogoProps {
  variant?: 'full' | 'icon' | 'symbol' | 'monochrome'
  size?: number
}

export default function BrandLogo({ variant = 'full', size = 44 }: BrandLogoProps) {
  const isMono = variant === 'monochrome'
  const primaryFill = isMono ? '#FFFFFF' : '#102C3E'
  const accentFill = isMono ? 'rgba(255, 255, 255, 0.25)' : '#3E7774'
  const strokeColor = isMono ? '#3E7774' : '#FFFFFF'

  const emblem = (
    <svg
      width={size}
      height={size}
      viewBox="0 0 120 120"
      fill="none"
      aria-hidden="true"
      style={{ flexShrink: 0 }}
    >
      {variant === 'icon' && <rect width="120" height="120" rx="28" fill="#102C3E" />}
      <path
        d="M44 26C31.5 26 24 35.5 24 47.5C24 58.2 29.8 66.8 32.8 78.6C35 87.4 37.8 94 42.6 94C47 94 48.6 85.4 53.2 81.4C55.4 79.5 58 79.5 60.2 81.4C64.8 85.4 66.4 94 70.8 94C75.6 94 78.4 87.4 80.6 78.6C83.6 66.8 89.4 58.2 89.4 47.5C89.4 35.5 81.9 26 69.4 26C63.6 26 60.2 28.6 56.7 28.6C53.2 28.6 49.8 26 44 26Z"
        fill={variant === 'icon' ? '#FFFFFF' : primaryFill}
      />
      <path
        d="M77 52L94 59.5V73.5C94 84.8 86.7 94.8 77 98.5C67.3 94.8 60 84.8 60 73.5V59.5L77 52Z"
        fill={accentFill}
        stroke={variant === 'icon' ? '#102C3E' : strokeColor}
        strokeWidth="3.5"
        strokeLinejoin="round"
      />
      <path d="M77 66V82M69 74H85" stroke="#FFFFFF" strokeWidth="4" strokeLinecap="round" />
    </svg>
  )

  if (variant !== 'full' && variant !== 'monochrome') {
    return emblem
  }

  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.65rem' }}>
      {emblem}
      <div style={{ textAlign: 'left', lineHeight: 1.1 }}>
        <div
          style={{
            fontFamily: 'var(--font-serif)',
            fontWeight: 700,
            fontSize: size * 0.42,
            color: isMono ? '#FFFFFF' : 'var(--primary)',
          }}
        >
          Rombines
        </div>
        <div
          style={{
            fontSize: size * 0.25,
            fontWeight: 600,
            letterSpacing: '0.03em',
            color: isMono ? 'rgba(255,255,255,0.85)' : 'var(--secondary)',
          }}
        >
          Dental Clinic
        </div>
      </div>
    </div>
  )
}
