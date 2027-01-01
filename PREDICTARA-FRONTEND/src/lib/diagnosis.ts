// Staff only, after submission. Never use these as feedback during a live test.
export const selectionReasons: Record<string, string> = {
  baseline: 'Establish a starting point',
  probe_foundation: 'Check the underlying idea after an error',
  check_prerequisite: 'Check an earlier concept after repeated errors',
  verify_without_help: 'Check independent understanding after a hint',
  probe_uncertainty: 'Explore what the learner was unsure about',
  verify_speed: 'Verify an unusually fast or untimed answer',
  check_consistency: 'Check consistency after a slower correct answer',
  resolve_inconsistency: 'Clarify a changed answer or conflicting evidence',
  vary_skill: 'Check the same idea with a different task',
  extend_coverage: 'Sample another topic',
  verify_reassessment: 'Check transfer after practice',
  collect_evidence: 'Gather more evidence on this topic',
  revisit_gap: 'Revisit a previous difficulty',
}

export const practiceSteps: Record<string, string> = {
  prerequisite: 'Review this building block first.',
  independent_check: 'Try a fresh question without hints.',
  explain: 'Explain the idea in your own words.',
  visual: 'Draw a diagram and label the parts.',
  check_steps: 'Compare each calculation with a worked example.',
  guided_practice: 'Follow a worked example, then try one alone.',
  real_life: 'Find an everyday example of this idea.',
  teacher: 'Ask your teacher to work through the difficult step with you.',
}
