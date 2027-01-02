export type Role = 'STUDENT' | 'TEACHER' | 'PARENT' | 'ADMIN' | 'SUPER_ADMIN'

export interface User {
  id: string
  email: string
  full_name: string
  role: Role
  grade_level: number
  section?: string | null
  school_id?: string | null
  target_goal?: string | null
  token?: string | null
}

export interface UserSummary {
  teaching_subjects?: string[]
  id: string
  email: string
  full_name: string
  role: Role
  grade_level: number
  section?: string | null
  school_id?: string | null
  created_at?: string | null
}

export interface Option {
  id: string
  key: string
  text: string
}

export interface PublicQuestion {
  id: string
  concept_id: string
  concept_name: string
  chapter_id?: string | null
  title: string
  prompt: string
  text?: string | null
  options: Option[]
  difficulty?: string
  category: string
  benchmark_seconds: number
}

export interface Chapter {
  id: string
  number: number
  name: string
  domain: string
  class_level: number
  subject: string
  prefix?: string
  concept_count?: number
  question_count?: number
}

export interface Topic {
  id: string
  name: string
  chapter_id?: string | null
  domain?: string | null
}

export interface Diagnosis {
  concept_id: string
  concept_name: string
  score: number
  status: 'mastered' | 'developing' | 'weak' | 'insufficient_evidence'
  mastery_label?: string
  gap_status?: 'none' | 'suspected' | 'confirmed'
  threshold_source?: string
  mastery_threshold?: number
  learning_objective?: string
  bloom_levels?: string[]
  confidence: number
  accuracy: number
  avg_time_seconds: number
  answer_changes: number
  error_patterns: string[]
  supporting_question_ids: string[]
  independent_question_ids?: string[]
  evidence_count?: number
  evidence_sessions?: number
  evidence_level?: string
  downstream_impact: string[]
  prerequisite_gap: boolean
  priority_rank: number
  reason: string
  first_attempt_accuracy?: number | null
  linked_prerequisites?: { concept_id: string; concept_name: string; status: string; source: string }[]
  candidate_misconceptions?: { id: string; name: string; evidence: string; follow_up: string }[]
  mastery_rule?: string | null
  persistent_gap?: boolean
}

export interface Prescription {
  step_number: number
  concept_id: string
  concept_name: string
  priority: string
  is_prerequisite_gap: boolean
  pedagogical_focus: string
  learning_objective?: string
  suggested_actions?: string[]
  recommended_duration_mins: number
  reason?: string | null
  is_additional?: boolean
}

export interface Impact {
  independent_improvement?: boolean
  concept_id: string
  concept_name: string
  mastery_before: number
  mastery_after: number
  delta: number
  status_progression: string
  is_projected: boolean
}

export interface RiskPrediction {
  needs_recheck?: boolean
  overall_risk_level: 'LOW' | 'MODERATE' | 'HIGH' | 'CRITICAL'
  risk_score: number
  blocked_future_topics: string[]
  longitudinal_trajectory_note: string
}

export interface GradedItem {
  bloom_level?: string
  bloom_source?: string
  selection?: { reason: string; prior_answers: number }
  attempts?: number
  validation_issue?: string | null
  question_id: string
  concept_id: string
  selected_option_id: string
  correct_option_id: string | null
  is_correct: boolean
  rationale?: string | null
  prompt?: string | null
  concept_name?: string | null
  selected_text?: string | null
  correct_text?: string | null
  first_selected_option_id?: string | null
  first_selected_text?: string | null
  first_attempt_correct?: boolean | null
  time_spent_seconds?: number | null
  answer_changes?: number | null
  unsure?: boolean
  hint_used?: boolean
  difficulty?: string | null
  category?: string | null
  benchmark_seconds?: number | null
  mistake_type?: string | null
}

export interface Tally { key: string; right: number; total: number }

/** One thing the student is judged on, 0-100 (null = too few answers to say). See cognitive.measures on the server. */
export interface Measure {
  key: 'effort' | 'trying' | 'basics' | 'reasoning' | 'harder' | 'consistency' | 'self_correction' | 'honesty'
  value: number | null
  part: number
  whole: number
  band: 'strong' | 'okay' | 'low' | null
}

/** How the student learns, from one test (see the server's services/cognitive.py). */
export type SkillEvidence = Tally & {
  provisional: number
  status: 'limited' | 'strong' | 'developing' | 'practice'
  review_topic?: { id: string; name?: string }
  concept_id?: string
  concept_name?: string
}
type WrittenStatus = 'open' | 'submitted' | 'marked'
export interface CognitiveProfile {
  bloom_evidence?: SkillEvidence[]
  bloom_chapters?: { id: string; name: string; bloom: Tally[]; evidence: SkillEvidence[]; written_status?: WrittenStatus }[]
  bloom_subject?: { name: string; tests: number; bloom: Tally[] }
  written_status?: WrittenStatus
  comprehensive?: { targets: Record<string, number>; percent: number | null }
  thinking: Tally[]
  bloom?: Tally[]
  bloom_provisional?: number
  difficulty: Tally[]
  speed: { fluent: number; careful: number; hasty: number; stuck: number }
  pace: { avg_seconds: number | null; expected_seconds: number | null }
  self_check: { changed: number; to_correct: number; to_incorrect: number; no_effect: number }
  focus: { first_half: number | null; second_half: number | null; first_half_seconds: number | null; second_half_seconds: number | null } | null
  mistakes: Record<string, number>
  help: { on_own: number; with_hint: number; hints: number; unsure: number }
  measures?: Measure[]
  session_quality?: { very_fast: number; timed: number; doubtful: boolean; expected_from: 'question' | 'difficulty' }
  foundations: { right: number; total: number } | null
  on_level: { right: number; total: number } | null
  history: { report_id: string; date: string | null; accuracy: number | null; is_current: boolean; bloom?: Tally[] }[]
}

export interface EvidenceSummary {
  total_questions: number
  correct_answers: number
  accuracy: number
  avg_time_per_question: number
  total_answer_revisions: number
  error_distribution: Record<string, number>
  first_attempt_correct?: number
  first_attempt_accuracy?: number
  changed_to_correct?: number
  changed_to_incorrect?: number
  /** Patterns across topics, from the report writer; or the most common kind of mistake when it recurs. */
  key_findings?: KeyFinding[]
}

export interface KeyFinding { finding: string; kind: 'misconception' | 'habit' | 'strength' | 'mistake_type'; questions: number[]; error_category?: string }

export interface Coverage { chapter_topics: number; tested: number; untested: { concept_id: string; concept_name: string }[] }

export interface PipelineResponse {
  student_id: string
  student_name: string
  attempt_id: string
  report_id: string
  session_id?: string | null
  graded_items: GradedItem[]
  evidence_summary: EvidenceSummary
  diagnoses: Diagnosis[]
  weak_concepts: string[]
  weak_concept_names: string[]
  prerequisite_gaps: string[]
  prerequisite_gap_names: string[]
  risk_prediction: RiskPrediction
  prescription: Prescription[]
  learning_impact: Impact[]
  moderator_status: string
}

export interface RetakeTarget {
  mode: 'chapter' | 'concept'
  chapter_id: string | null
  concept_id: string | null
}

export interface ClassComparison { scope: 'class' | 'grade'; label: string; peers: number; enough: boolean; average?: number; above_share?: number | null; concepts?: Record<string, number> }

/** Written by Gemini from the report (POST /report/{id}/focus-plan). Parents get only some fields. */
export interface FocusPlan {
  summary: string
  focus: { concept_id: string; why: string; teach?: string; check_question?: string; minutes?: number | null }[]
  ask_student?: string[]
  watch_for?: string
  strength?: string
  home_tip?: string
}

export interface ReasoningTask { skill: string; prompts: string[] }
export type StepReview = { scores: (number | null)[]; feedback: string }
export type Reasoning = {
  answers: Record<string, ReasoningTask & { steps: string[] }>
  review?: Record<string, StepReview>
}
export type Retention = {
  id: string; day: number; due_at: string; source_id: string; result_id?: string
  status: 'upcoming' | 'due' | 'missed' | 'completed'
  subject?: string; tested_at?: string
  comparison?: { elapsed_days: number; matched: number; before: number | null; after: number | null }
}
export type SkillRecord = {
  confidence: 'none' | 'limited' | 'medium' | 'high'; sessions: number
  n: number; earned: number; possible: number; raw_earned: number; raw_possible: number; observed: number; provisional: number
}
export type LearningHistory = {
  tests: number
  skills: Record<string, SkillRecord>
  chapters: { id: string; name?: string; number?: number; cells: Record<string, SkillRecord> }[]
  plan: { skill: string; concept_id?: string; name?: string; report_id: string; missed: number; supported: boolean }[]
}

export interface Report {
  reasoning?: Reasoning
  retention?: Retention[]
  learning_history?: LearningHistory
  creative_task?: { prompt: string; answer?: string; feedback?: string; score?: number } | null
  followups?: FollowupBrief[]
  graded_items?: GradedItem[]
  chapter_results?: { id: string; name: string; number: number; correct: number; total: number; unsure: number }[]
  class_comparison?: ClassComparison | null
  coverage?: Coverage | null
  cognitive_profile?: Partial<CognitiveProfile>
  retake?: RetakeTarget | null
  is_reassessment?: boolean
  assessment_id?: string | null
  chapter_id?: string | null
  learning_difficulty_note?: string | null
  id: string
  attempt_id: string
  student_id: string
  student_name: string
  grade?: string | null
  grade_level?: number | null
  subject?: string | null
  created_at: string | null
  dispatched_at: string | null
  moderator_status: string
  awaiting_review: boolean
  teacher_remarks?: string | null
  evidence_summary: Partial<EvidenceSummary>
  diagnoses_matrix: Diagnosis[]
  weak_concepts: string[]
  prerequisite_gaps: string[]
  risk_prediction: Partial<RiskPrediction>
  prescription: Prescription[]
  learning_impact: Impact[]
  student_report: string | null
  parent_report: string | null
  teacher_report: string | null
  admin_summary: string | null
}

export interface Dashboard {
  next_action?: { type: 'diagnostic' } | { type: 'practice'; concept_id: string } | ({ type: 'reassess' } & RetakeTarget)
  user_id: string
  student_name?: string | null
  grade_level?: number | null
  total_assessments: number
  diagnostic_count: number
  reassessment_count: number
  concept_mastery: Diagnosis[]
  weak_concepts: string[]
  prerequisite_gaps: string[]
  completed_modules: string[]
  pending_modules: string[]
  recommended_modules?: { module_id: string; concept_id: string; concept_name: string | null; is_prerequisite: boolean; is_additional: boolean; reason: string | null; status: 'pending' | 'in_progress' | 'completed'; progress_percent: number }[]
  persistent_gaps?: string[]
  practice_stats: {
    total_practice_attempts: number
    first_attempt_accuracy: number | null
    subsequent_attempt_accuracy: number | null
    right_on_own?: number
    right_after_hint?: number
    right_after_solution?: number
  }
  next_recommended_activity: string
  assessment_history: { id: string; mode: string; is_reassessment: boolean; completed_at: string | null; time_spent_seconds: number }[]
}

export interface Progress {
  student_id: string
  assessments: number
  timeline: {
    report_id: string
    date: string
    subject?: string | null
    accuracy: number | null
    questions?: number
    risk_level?: string
    is_reassessment: boolean
  }[]
  concepts: {
    concept_id: string
    concept_name: string
    latest: number
    change: number | null
    points: { date: string; score: number; status: string }[]
  }[]
  summary: {
    first_accuracy: number | null
    latest_accuracy: number | null
    accuracy_change: number | null
    mastered_concepts: number
    concepts_tracked: number
  }
}

export interface Module {
  module_id: string
  concept_id: string
  concept_name: string
  order: number
  is_prerequisite: boolean
  is_additional?: boolean
  additional_reason?: string | null
  needs_teacher_support?: boolean
  micro_explanation: string
  guided_activities?: { activity: string; success_looks_like: string }[]
  watch_out_for?: string[]
  resources?: { id: string; title: string; url: string; kind: string; description: string }[]
  worked_examples: { problem: string; step_by_step: string[]; solution: string; from_your_test?: boolean }[]
  practice_questions: PublicQuestion[]
  completion_status: 'pending' | 'in_progress' | 'completed'
  progress_percent: number
  /** Right answers by the help they needed (see the server's learning.help_record). */
  help_record?: HelpRecord | null
}

export interface HelpRecord { on_own: number; after_hint: number; after_solution: number; last_on_own: string | null; last_with_help: string | null }

export interface PracticeResult {
  is_correct: boolean
  is_first_attempt: boolean
  correct_option_id: string | null
  rationale?: string | null
  solution_steps: string[]
  /** A wrong first try: a hint (cue) and another go, without the answer. */
  can_retry?: boolean
  cue?: string | null
  help_level?: 'on_own' | 'after_hint' | 'after_solution'
}

export interface AdaptiveView {
  session_id: string
  status: string
  report_id?: string | null
  question: PublicQuestion | null
  progress: {
    answered: number
    min_questions: number
    max_questions: number
    done: boolean
  }
}

export interface QueueItem {
  validation?: { compared: number; matched: number; skipped: number } | null
  escalated?: boolean
  can_validate?: boolean
  id: string
  attempt_id: string
  student_id: string | null
  student_name: string
  grade: string
  subject: string
  submitted_at: string
  sla_remaining: string
  status: 'PENDING' | 'APPROVED'
  ai_summary: string
  detected_gap: string
  teacher_remarks: string
  dispatched_at: string | null
}

// -------------------------------------------------------------
// Classes, assignments and parent messages
// -------------------------------------------------------------
export interface ClassInfo {
  school_id?: string | null
  weekly_summaries: boolean | null
  id: string
  name: string
  grade_level: number
  subject: string
  teacher_id: string | null
  teacher_name: string | null
  student_count: number
  join_code: string | null
  can_manage: boolean
  mine: boolean
}

export type AssignmentKind = 'skill_check' | 'lesson'
export type AssignmentStatus = 'done' | 'started' | 'not_started'

export interface Assignment {
  id: string
  class_id: string
  title: string
  kind: AssignmentKind
  chapter_id: string | null
  concept_id: string | null
  target_name: string
  note: string | null
  due_at: string | null
  created_at: string | null
  overdue: boolean
}

export interface ClassAssignment extends Assignment {
  targeted: boolean
  done: number
  started: number
  students: number
  by_student: Record<string, AssignmentStatus>
}

export interface MyAssignment extends Assignment {
  subject: string
  chapter_ids?: string[] | null
  class_name: string
  grade_level: number
  status: AssignmentStatus
  done_at: string | null
}

export interface RosterRow {
  id: string
  full_name: string
  email: string
  latest_accuracy: number | null
  latest_report_id: string | null
  last_active: string | null
  skill_checks: number
  weak_topics: number
  assignments_total: number
  assignments_done: number
}

export interface ClassDetail {
  class: ClassInfo
  students: RosterRow[]
  assignments: ClassAssignment[]
}

export interface Message {
  id: string
  student_id: string
  sender_name: string
  sender_role: Role
  kind: 'note' | 'progress' | 'reply'
  body: string
  created_at: string
  mine: boolean
  delivery: Record<string, unknown>
}

export interface Thread {
  student_id: string
  student_name: string
  unread: number
  last: Message | null
}

export interface ThreadDetail {
  student_id: string
  student_name: string
  has_parent: boolean
  messages: Message[]
}

export interface ContactSettings {
  whatsapp_number: string | null
  whatsapp_opt_in: boolean
  whatsapp_live: boolean
}

// ------------------------------------------------------------------------------------------------
// Follow-ups on report findings (server: api/followups.py, services/activities.py)
// ------------------------------------------------------------------------------------------------
export type FollowupStatus = 'not_started' | 'in_progress' | 'waiting_week' | 'recheck_ready' | 'to_review' | 'closed'
export type FollowupStageId = 'verify' | 'teach' | 'apply' | 'reflect' | 'recheck' | 'done'
export type Rubric = Record<string, boolean>

export interface StageScore { right: number; total: number; rubric: Rubric | null }

export interface FollowupSummary {
  verify: StageScore | null
  apply: StageScore | null
  recheck: StageScore | null
  teach: { total: number; on_own: number; after_hint: number; second_try: number; after_solution: number } | null
  teach_skipped: boolean
  reflection: string | null
  check_suggests: 'seen' | 'not_seen' | null
  outcome: 'secure' | 'improving' | 'not_yet' | null
  recheck_early: boolean
}

export interface FollowupBrief {
  id: string
  student_id: string
  student_name: string | null
  activity_id: string
  title: string
  concept_id: string | null
  report_id: string | null
  stage: FollowupStageId
  status: FollowupStatus
  recheck_due_at: string | null
  verdict: 'confirmed' | 'revised' | 'dismissed' | null
  verdict_note?: string | null
  teacher_rubric?: Rubric | null
  created_at: string | null
  completed_at: string | null
  reviewed_at: string | null
  summary: FollowupSummary | null
}

export interface LoopItem {
  id: string
  kind: 'choice' | 'text'
  prompt: string
  options?: { id: string; text: string }[]
  explain?: boolean
  explain_prompt?: string | null
  tries?: number
  hint?: string | null
  cue?: string | null
  solution?: string | null
  correct_option_id?: string | null
  fails?: Record<string, string[]>
  answer?: { tries?: string[]; correct?: boolean; help?: string | null; hint?: boolean; explanation?: string | null; text?: string | null }
}

export interface LoopStage {
  id: Exclude<FollowupStageId, 'done'>
  title: string
  intro: string | null
  reached: boolean
  skipped: boolean
  items: LoopItem[]
  example: { title: string; figure: { length: number; breadth: number; unit: string } | null; steps: string[]; tip: string } | null
}

export interface FollowupDetail extends FollowupBrief {
  is_student: boolean
  loop: {
    title: string
    summary_text: string | null
    stage: FollowupStageId
    current_item_id: string | null
    recheck_due_at: string | null
    recheck_open: boolean
    rubric: { id: string; label: string }[]
    stages: LoopStage[]
  } | null
}

export interface FollowupActivity { id: string; title: string; summary: string | null; applies_to: string[]; recheck_after_days: number }

export interface FollowupQueue {
  needs_check: { student_id: string; student_name: string | null; report_id: string; report_date: string | null; activity_id: string; title: string; concept_id: string; topics: { concept_id: string; concept_name: string | null; status: string; score: number | null }[] }[]
  to_verdict: FollowupBrief[]
  waiting: FollowupBrief[]
  recheck_due: FollowupBrief[]
  to_review: FollowupBrief[]
  finished: FollowupBrief[]
}
