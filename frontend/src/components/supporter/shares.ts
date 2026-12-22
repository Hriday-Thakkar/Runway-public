import type { SharingScope } from '@/data/contract'

const ORDER: SharingScope[] = ['status', 'schedule', 'grades']

/** What a student shares and does not, in a fixed order: { shared: ['status', 'schedule'], not: ['grades'] }. */
export function shareSplit(shares: SharingScope[]) {
  return { shared: ORDER.filter((s) => shares.includes(s)), not: ORDER.filter((s) => !shares.includes(s)) }
}

/** Roster footer: "Shares: Status, schedule. Not shared: grades." */
export function sharesLine(shares: SharingScope[]): string {
  const { shared, not } = shareSplit(shares)
  const list = shared.join(', ')
  const head = `Shares: ${list.charAt(0).toUpperCase()}${list.slice(1)}.`
  return not.length ? `${head} Not shared: ${not.join(', ')}.` : head
}
