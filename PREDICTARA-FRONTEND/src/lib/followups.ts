/** Labels for follow-ups (shared by the follow-up components and pages). */
import type { StatusKey } from '../components/ui'
import type { FollowupStatus, FollowupSummary } from './types'

export const FOLLOWUP_STATUS: Record<FollowupStatus, { status: StatusKey; label: string }> = {
  not_started: { status: 'neutral', label: 'Not started' },
  in_progress: { status: 'warning', label: 'In progress' },
  waiting_week: { status: 'neutral', label: 'Recheck in a week' },
  recheck_ready: { status: 'warning', label: 'Recheck ready' },
  to_review: { status: 'warning', label: 'Ready for review' },
  closed: { status: 'good', label: 'Closed' },
}

export const OUTCOME: Record<NonNullable<FollowupSummary['outcome']>, { status: StatusKey; label: string; text: string }> = {
  secure: { status: 'good', label: 'Secure a week later', text: 'Right a week later, on a new question, with every check met.' },
  improving: { status: 'warning', label: 'Improving', text: 'Better than at the start, but not every check is met yet.' },
  not_yet: { status: 'critical', label: 'Not yet', text: 'Still mixed up a week later: teach it again another way.' },
}

export const VERDICT: Record<string, string> = {
  confirmed: 'Finding confirmed',
  revised: 'Finding changed',
  dismissed: 'Finding not seen',
}

