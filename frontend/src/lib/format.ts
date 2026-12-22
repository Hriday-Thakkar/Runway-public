// Formatting helpers that follow DESIGN.md §8 (copy rules).
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const DAYS_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

/** Parse "2026-12-11" or "2026-12-11T11:00" as local time (no timezone shift). */
export function parseLocal(s: string): Date {
  const [d, t = '00:00'] = s.split('T')
  const [y, m, day] = d.split('-').map(Number)
  const [h, mi] = t.split(':').map(Number)
  return new Date(y, m - 1, day, h, mi)
}

export const dayShort = (d: Date) => DAYS[d.getDay()]
export const monthDay = (d: Date) => `${MONTHS[d.getMonth()]} ${d.getDate()}`
export const weekdayMonthDay = (d: Date) => `${dayShort(d)} ${monthDay(d)}`
export const longDate = (d: Date) => `${DAYS_LONG[d.getDay()]}, ${MONTHS_LONG[d.getMonth()]} ${d.getDate()}`

/** "11:59 pm", "7:15 pm", "11:00 am" */
export function clock(d: Date): string {
  const h = d.getHours()
  const m = d.getMinutes()
  const h12 = h % 12 === 0 ? 12 : h % 12
  return `${h12}:${String(m).padStart(2, '0')} ${h < 12 ? 'am' : 'pm'}`
}

/** Hour number from the plan data (10, 14.5) to "10:00" for button labels. */
export function hourLabel(h: number): string {
  const whole = Math.floor(h)
  const mins = Math.round((h - whole) * 60)
  return `${whole}:${String(mins).padStart(2, '0')}`
}

export const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n, d.getHours(), d.getMinutes())
export const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate())

export function numberWord(n: number): string {
  return ['Zero', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten'][n] ?? String(n)
}

/** Grade-bar scale is 70% -> 100% (DESIGN §3.13). */
export const gradePos = (pct: number) => Math.max(0, Math.min(100, ((pct - 70) / 30) * 100))

export const hours = (h: number) => `${h} h`

/** Hour of day without am/pm for compact ranges: 14.5 -> "2:30", 10 -> "10", 0 -> "12". */
export function shortHour(h: number): string {
  const whole = Math.floor(h)
  const mins = Math.round((h - whole) * 60)
  const h12 = whole % 12 === 0 ? 12 : whole % 12
  return mins ? `${h12}:${String(mins).padStart(2, '0')}` : String(h12)
}

/** Block time range in the week grid: "10–12", "2–3:30", "7–8:30". */
export const rangeLabel = (start: number, end: number) => `${shortHour(start)}–${shortHour(end)}`

/** Hour of day as a number from a local ISO time: "2026-12-01T14:30" -> 14.5. */
export const hourOf = (iso: string) => Number(iso.slice(11, 13)) + Number(iso.slice(14, 16)) / 60

/** Gutter label: 8 -> "8 am", 12 -> "12 pm", 22 -> "10 pm". */
export const gutterLabel = (h: number) => `${h % 12 === 0 ? 12 : h % 12} ${h < 12 ? 'am' : 'pm'}`

/** View-log times: "Today 9:24 am", "Tue 8:14 pm" within the last week, else "Fri Nov 20". */
export function recentLabel(iso: string, today: string): string {
  const d = parseLocal(iso)
  const days = Math.round((startOfDay(parseLocal(today.slice(0, 10))).getTime() - startOfDay(d).getTime()) / 86_400_000)
  const time = iso.includes('T') ? ` ${clock(d)}` : ''
  if (days === 0) return `Today${time}`
  if (days > 0 && days < 7) return `${dayShort(d)}${time}`
  return weekdayMonthDay(d)
}
/** Supporter "Updated …" times: "today 9:12 am", "yesterday", "Tue", else "Nov 20". Lowercase, to follow "Updated". */
export function updatedLabel(iso: string, today: string): string {
  const d = parseLocal(iso)
  const days = Math.round((startOfDay(parseLocal(today.slice(0, 10))).getTime() - startOfDay(d).getTime()) / 86_400_000)
  if (days === 0) return iso.includes('T') ? `today ${clock(d)}` : 'today'
  if (days === 1) return 'yesterday'
  if (days > 1 && days < 7) return dayShort(d)
  return monthDay(d)
}

/** Busy-strip week names: "This week" for the week holding `today`, else its Monday ("Dec 7"). */
export function weekName(start: string, today: string): string {
  const s = startOfDay(parseLocal(start)).getTime()
  const t = startOfDay(parseLocal(today.slice(0, 10))).getTime()
  return t >= s && t < s + 7 * 86_400_000 ? 'This week' : monthDay(parseLocal(start))
}

/** Compact clock for sentences: "11 am", "7:30 pm" (DESIGN 03 "Fri Dec 11, 11 am"). */
export function clockShort(d: Date): string {
  const h = d.getHours()
  return `${shortHour(h + d.getMinutes() / 60)} ${h < 12 ? 'am' : 'pm'}`
}

/** "Fri Dec 11, 11 am" for timed items, "Wed Dec 16" for all-day dates. */
export const dueLabel = (iso: string) => (iso.includes('T') ? `${weekdayMonthDay(parseLocal(iso))}, ${clockShort(parseLocal(iso))}` : weekdayMonthDay(parseLocal(iso)))

/** Date -> "2026-12-07" (local). */
export const isoDate = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** The Monday of the week that holds `day` ("2026-12-09" -> "2026-12-07"). */
export function mondayOf(day: string): string {
  const d = parseLocal(day.slice(0, 10))
  return isoDate(addDays(d, -((d.getDay() + 6) % 7)))
}
