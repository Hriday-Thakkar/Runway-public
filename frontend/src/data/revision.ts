// POST /api/classes/{key}/revision: practice questions for the class's next exam or quiz, made from its
// Canvas files on the server (backend/app/revision). The demo layer returns a small fixed set for STAT.
import type { RevisionSet } from './contract'
import { api, ApiFailure, seg } from './api'
import { demoFlags, wait } from './demoFlags'
import { DEMO } from './mode'

const NOTES = 'Week 12 notes.pdf'

function demoSet(key: string): RevisionSet {
  if (key !== 'STAT') throw new ApiFailure(409, 'no_materials', "Runway hasn't read any course files for this class yet, so there's nothing to make questions from.")
  return {
    classKey: 'STAT',
    exam: { name: 'Midterm 2', date: '2026-12-11', type: 'exam' },
    requested: 2,
    verified: 2,
    materialsUsed: 1,
    materialsHeld: 0,
    questions: [
      {
        question: 'What happens to the standard error as the sample size grows?',
        choices: ['It grows', 'It shrinks', 'It stays the same', 'It doubles'],
        correctIndex: 1,
        answer: 'It shrinks. The notes say the standard error shrinks as the sample size grows.',
        topic: 'Standard error',
        source: { name: NOTES, excerpt: 'The standard error shrinks as the sample size grows.' },
      },
      {
        question: 'What does a confidence interval give?',
        choices: ['The exact value of the parameter', 'The sample size needed', 'A range of plausible values for a parameter', 'The p-value of a test'],
        correctIndex: 2,
        answer: 'A range of plausible values for a parameter. The notes define it that way.',
        topic: 'Confidence intervals',
        source: { name: NOTES, excerpt: 'A confidence interval gives a range of plausible values for a parameter.' },
      },
    ],
  }
}

export async function makeRevisionSet(key: string): Promise<RevisionSet> {
  const k = key.toUpperCase()
  if (!DEMO) return api<RevisionSet>(`/classes/${seg(k)}/revision`, { method: 'POST', body: {} })
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  if (flags.fail === 'revision') throw new ApiFailure(503, 'model_unavailable', "Runway couldn't reach the AI just now. Try again shortly.")
  return demoSet(k)
}
