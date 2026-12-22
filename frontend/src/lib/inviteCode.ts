// Invite codes (contract 3.7): 10 characters without look-alikes, shown as "K7QM4-XPA9R".
// The server is the judge; this only spares a round trip for something that can't be a code.

export const INVITE_CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'

/** What the person typed, as the server reads it (upper case, no spaces or dash), or null. */
export function normalizeInviteCode(text: string): string | null {
  const code = text.replace(/[\s-]/g, '').toUpperCase()
  if (code.length !== 10 || [...code].some((c) => !INVITE_CODE_ALPHABET.includes(c))) return null
  return code
}

/** "K7QM4XPA9R" → "K7QM4-XPA9R" */
export const formatInviteCode = (code: string) => `${code.slice(0, 5)}-${code.slice(5)}`
