/** "98.0%" from 50 of 51; a perfect score reads "100%" as in the mock-up. */
export const pct = (passed: number, n: number) => `${((passed / n) * 100).toFixed(passed === n ? 0 : 1)}%`
