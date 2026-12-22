// Only the icons in design/icons/. Paths copied exactly; colour comes from currentColor.
const ICONS = {
  bell: { size: 18, stroke: 1.7, d: 'M9 2.5a4.5 4.5 0 0 0-4.5 4.5v3.3L3 12.5h12l-1.5-2.2V7A4.5 4.5 0 0 0 9 2.5ZM7.3 15a1.8 1.8 0 0 0 3.4 0' },
  settings: { size: 18, stroke: 1.7, d: 'M9 1.8v2.1M9 14.1v2.1M1.8 9h2.1M14.1 9h2.1M3.9 3.9l1.5 1.5M12.6 12.6l1.5 1.5M3.9 14.1l1.5-1.5M12.6 5.4l1.5-1.5', extra: <circle cx="9" cy="9" r="2.4" /> },
  sync: { size: 18, stroke: 1.7, d: 'M14.5 6.5A6 6 0 0 0 3.6 6.4M3.5 11.5a6 6 0 0 0 10.9.1M14.7 2.8v3.9h-3.9M3.3 15.2v-3.9h3.9' },
  check: { size: 14, stroke: 2, d: 'm3 7.4 2.6 2.6L11 4.5' },
  close: { size: 14, stroke: 2, d: 'M4 4l6 6M10 4l-6 6' },
  send: { size: 18, stroke: 2, d: 'M9 15V3M4 8l5-5 5 5' },
  'arrow-up': { size: 16, stroke: 2, d: 'M8 13V3M3.5 7.5 8 3l4.5 4.5' },
  'arrow-down': { size: 16, stroke: 2, d: 'M8 3v10M3.5 8.5 8 13l4.5-4.5' },
  'arrow-flat': { size: 16, stroke: 2, d: 'M3 8h10' },
  'arrow-right': { size: 22, stroke: 2, d: 'M4 11h14M13 6l5 5-5 5' },
  'chevron-right': { size: 18, stroke: 1.5, d: 'm7 4 5 5-5 5' },
  document: { size: 12, stroke: 1.5, d: 'M3 1.5h4.5L9.5 3.5v7H3z' },
} as const

export type IconName = keyof typeof ICONS

export function Icon({ name, size, label }: { name: IconName; size?: number; label?: string }) {
  const i = ICONS[name]
  const s = size ?? i.size
  const vb = i.size
  return (
    <svg
      width={s}
      height={s}
      viewBox={`0 0 ${vb} ${vb}`}
      fill="none"
      stroke="currentColor"
      strokeWidth={i.stroke}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={label ? undefined : true}
      aria-label={label}
      role={label ? 'img' : undefined}
    >
      {'extra' in i ? i.extra : null}
      <path d={i.d} />
    </svg>
  )
}

export function Logo({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 26 26" aria-hidden="true">
      <circle cx="13" cy="13" r="13" fill="#0a1317" />
      <path d="M13 6.5v13" stroke="#ffffff" strokeWidth="1.6" strokeLinecap="round" strokeDasharray="2.2 2.6" />
      <circle cx="8.5" cy="16" r="1.4" fill="#ffffff" />
      <circle cx="17.5" cy="16" r="1.4" fill="#ffffff" />
      <circle cx="8.5" cy="10.5" r="1.4" fill="#ffffff" opacity=".55" />
      <circle cx="17.5" cy="10.5" r="1.4" fill="#ffffff" opacity=".55" />
    </svg>
  )
}
