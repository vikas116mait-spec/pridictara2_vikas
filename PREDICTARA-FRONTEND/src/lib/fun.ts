/* Logic behind the student-side celebrations: confetti, cheers, levels and badges.
   Everything is computed from the student's real activity; nothing is invented. */
import { Award, BookOpenCheck, Brain, Crosshair, Dumbbell, Rocket, TrendingUp, type LucideIcon } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { tr } from './i18n'

// -------------------------------------------------------------
// Confetti
// -------------------------------------------------------------
const COLORS = ['#257de0', '#6a4ce2', '#00b894', '#f2a600', '#ee7fac', '#f47230']

export interface Piece { id: number; left: number; delay: number; duration: number; color: string; dx: number; rot: number; w: number; h: number; round: boolean }

const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** Returns the pieces to draw (pass them to <ConfettiLayer>) and a function that fires a burst. Skipped when the user prefers less motion. */
export function useConfetti() {
  const [pieces, setPieces] = useState<Piece[]>([])
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const seq = useRef(0)

  const burst = useCallback((amount = 70) => {
    if (reducedMotion()) return
    const next: Piece[] = Array.from({ length: amount }, () => {
      const w = 6 + Math.random() * 6
      return {
        id: seq.current++,
        left: Math.random() * 100,
        delay: Math.random() * 0.25,
        duration: 1.6 + Math.random() * 1.2,
        color: COLORS[Math.floor(Math.random() * COLORS.length)],
        dx: (Math.random() - 0.5) * 240,
        rot: (Math.random() - 0.5) * 1080,
        w,
        h: Math.random() < 0.5 ? w : w * 0.45,
        round: Math.random() < 0.3,
      }
    })
    setPieces(next)
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(() => setPieces([]), 3200)
  }, [])

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])

  return { pieces, burst }
}

// -------------------------------------------------------------
// Cheers: varied wording, picked by a stable seed so a re-render never changes the message.
// -------------------------------------------------------------
const pick = (list: string[], seed: string) => {
  let h = 0
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) >>> 0
  return tr(list[h % list.length])
}

export const cheerRight = (seed: string) => pick(['Correct! 🎉', 'Nailed it! 🙌', 'Brilliant! ✨', 'You got it! 💪', 'Spot on! 🎯'], seed)
export const cheerWrong = (seed: string) => pick(['Not quite — here’s the trick:', 'Almost! Let’s see why:', 'Good try — here’s how to think about it:'], seed)

/** A one-line, kind headline for a result, by accuracy (0–1). */
export function resultHeadline(accuracy: number) {
  if (accuracy >= 0.85) return { title: tr('Outstanding work! 🌟'), sub: tr('You really know this chapter. Keep the streak going.') }
  if (accuracy >= 0.6) return { title: tr('Nice work — you’re on your way! 🚀'), sub: tr('A few ideas need polishing. Your path below shows exactly which ones.') }
  if (accuracy >= 0.4) return { title: tr('Good effort! 💪'), sub: tr('Now we know exactly what to practise. Small steps, big progress.') }
  return { title: tr('Great start — every expert begins here 🌱'), sub: tr('Each wrong answer told us where to help. Let’s build it up together, one step at a time.') }
}

/** A short encouraging message when a test crosses a milestone, or null. */
export function milestoneMessage(answered: number, total: number) {
  if (!total) return null
  const r = answered / total
  if (answered === total) return tr('All done! Submit when you’re ready 🎉')
  if (r >= 0.75) return tr('Almost there — finish strong! 💪')
  if (r >= 0.5) return tr('Halfway there! You’re doing great ✨')
  if (r >= 0.25) return tr('Great start — keep going! 🚀')
  return null
}

/** Shows a milestone message for a few seconds each time a new one is reached. */
export function useMilestone(answered: number, total: number) {
  const msg = milestoneMessage(answered, total)
  const [shown, setShown] = useState<string | null>(null)
  const last = useRef<string | null>(msg)
  useEffect(() => {
    if (!msg || msg === last.current) return
    last.current = msg
    setShown(msg)
    const t = setTimeout(() => setShown(null), 3000)
    return () => clearTimeout(t)
  }, [msg])
  return shown
}

// -------------------------------------------------------------
// Levels and badges
// -------------------------------------------------------------
export interface Activity {
  assessments: number
  reassessments: number
  practiceAnswers: number
  firstTryAccuracy: number | null
  modulesCompleted: number
  conceptsMastered: number
  accuracyChange: number | null
}

const TITLES = ['Curious Starter', 'Explorer', 'Thinker', 'Problem Solver', 'Rising Star', 'Mastermind', 'Legend']

/** Points for real work: tests, practice, finished modules and mastered concepts. */
export function levelFor(a: Activity) {
  const xp = a.assessments * 50 + a.practiceAnswers * 5 + a.modulesCompleted * 40 + a.conceptsMastered * 25
  // Each level needs 100 more points than the last: 100, 200, 300…
  let level = 1
  let floor = 0
  while (xp >= floor + level * 100) {
    floor += level * 100
    level++
  }
  const need = level * 100
  return { xp, level, title: tr(TITLES[Math.min(level - 1, TITLES.length - 1)]), into: xp - floor, need }
}

export interface Badge { id: string; title: string; how: string; icon: LucideIcon; tone: string; earned: boolean }

export function badgesFor(a: Activity): Badge[] {
  return [
    { id: 'first', title: tr('First steps'), how: tr('Take your first skill check'), icon: Rocket, tone: 'from-brand-500 to-brand-700', earned: a.assessments >= 1 },
    { id: 'module', title: tr('Lesson finisher'), how: tr('Finish a lesson'), icon: BookOpenCheck, tone: 'from-emerald-500 to-teal-600', earned: a.modulesCompleted >= 1 },
    { id: 'practice', title: tr('Practice pro'), how: tr('Answer 10 practice questions'), icon: Dumbbell, tone: 'from-orange-400 to-rose-500', earned: a.practiceAnswers >= 10 },
    { id: 'sharp', title: tr('Sharp shooter'), how: tr('Get 80% right first try (5+ answers)'), icon: Crosshair, tone: 'from-pink-500 to-fuchsia-600', earned: a.practiceAnswers >= 5 && (a.firstTryAccuracy ?? 0) >= 0.8 },
    { id: 'master', title: tr('Concept champion'), how: tr('Master 3 concepts'), icon: Award, tone: 'from-amber-400 to-orange-500', earned: a.conceptsMastered >= 3 },
    { id: 'comeback', title: tr('Comeback'), how: tr('Take a skill check again to see your progress'), icon: Brain, tone: 'from-violet-500 to-indigo-600', earned: a.reassessments >= 1 },
    { id: 'rising', title: tr('On the rise'), how: tr('Beat your first score'), icon: TrendingUp, tone: 'from-sky-400 to-brand-600', earned: (a.accuracyChange ?? 0) > 0 },
  ]
}

