// Same shape as `SyncLine` in data/contract.ts; kept local so the unit tests compile without the @/ alias.
type SyncLine = { text: string; done: boolean }

/** "Found your courses · 5 courses" -> label "Found your courses", count "5 courses". The count is everything after the first " · ". */
export function splitLine(text: string): { label: string; count: string } {
  const at = text.indexOf(' · ')
  return at < 0 ? { label: text, count: '' } : { label: text.slice(0, at), count: text.slice(at + 3) }
}

/** The line being worked on: the first one not done, or -1 when every line is done. */
export function currentLine(lines: SyncLine[]): number {
  return lines.findIndex((l) => !l.done)
}

/** "Connected to canvas.wisc.edu" -> "canvas.wisc.edu", from the first log line; null before it arrives. */
export function canvasHost(lines: SyncLine[]): string | null {
  const m = /^Connected to (\S+)$/.exec(lines[0]?.done ? lines[0].text : '')
  return m ? m[1] : null
}

/** Progress as a whole percent in 0..100, for the bar width and aria-valuenow. */
export function percent(progress: number): number {
  return Number.isFinite(progress) ? Math.round(Math.min(Math.max(progress, 0), 1) * 100) : 0
}
