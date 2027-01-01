# Predictara cognitive diagnostic engine

## Use the changes

- **Student** — Open Skill check, choose a single chapter or topic, then select More choices and One at a time. Combined chapters keep their fixed format. The full test remains available. After submission, open the learning profile to see the Bloom breakdown and the recovery path to practise.
- **Teacher or admin** — In Question bank, review a question, its solution, primary Bloom level, response time, objective, prerequisite links and any review flags. Use Edit and approve to confirm or correct the metadata. Open a completed report and expand the answer review to see why each adaptive question was chosen. Reports keep their existing class and subject permissions.
- **Teacher validation** — In the review queue, inspect the answers before viewing the diagnosis. A judgement of no clear gap allows an optional separate rating of independent mastery. Skipping this rating leaves it out of calibration. Saving the judgement does not release the report.

## Design and audit

| Requirement | Previous behaviour | Current behaviour |
|---|---|---|
| 1. Selection | One-step difficulty change on every response | Select a probe using response history, topic coverage, evidence quality and the available bank. Record the reason with the session. |
| 2. Difficulty | The bank treated advanced as hard | Four independent levels. Mixed full tests aim for 6 easy, 8 medium, 4 hard and 2 advanced. Adaptive tests can draw from all available levels. |
| 3. Bloom | Five general cognitive categories | One primary tag per item. Six possible levels, reported separately from difficulty. |
| 4. Concepts | Concept scores and previous statuses | Use earlier evidence for that learner, grade and subject. Distinguish a suspected gap from repeated independent difficulty. |
| 5. Responses | Time, first choice, changes, help and uncertainty | Use these in selection. Retain hint use even if the final answer is unsure. Selection count means the first choice plus changes. |
| 6. Misconceptions | A single distractor could supply a cause | Only repeated independent distractor categories qualify as a recurring pattern. Curriculum suggestions remain hypotheses for review. |
| 7. Mastery | A correct pair could pass on recall alone | Require transfer evidence and independent answers. Keep raw accuracy and mastery distinct. |
| 8. Adaptation | Four identical results could end the test | Check for unfinished topic pairs, unreliable answers and available prerequisites. |
| 9. Bank | Existing answer-key validation and approval | Reject duplicate wording within a concept. Flag similar numerical templates, missing explanations and suggested tags. |
| 10. Intervention | Existing lessons and practice | Show an objective and action for each step. Include independent rechecks, worked examples and teacher support. Interactive examples cover PAT-01, PAT-02, FRC-02, FRC-09, MAG6-02 and MAG6-04. |
| 11. Reassessment | Previously used items could reappear | Exclude delivered IDs and normalized prompts from submitted checks for the learner, grade and subject. Compare like topics. A higher assisted mark alone cannot trigger an improvement celebration. |
| 12. CIG | Concept and dependency edges | Reject conflicting chapter mappings, filter unusable rows and follow direct prerequisite links. The verified bank adds only same-subject prerequisite probes. |
| 13. Validation | Existing regression suite | Additional simulated learner profiles, teacher access, storage, fresh stock, review and calibration tests live in PREDICTARA-BACKEND/tests/test_cde.py. |

## Interpreting the results

The starting difficulty is medium, or hard if all selected topics were previously mastered. Two consecutive independently timed answers can move the target. A hint, an unusually fast answer, a changed choice or uncertainty prompts verification when suitable questions exist. Two independent errors can trigger a prerequisite check. Ranking favours new tasks and a different skill when useful. Shuffling breaks ties.

The engine keeps the four existing status codes so older dashboards continue to work.

| Status | Report label | Interpretation |
|---|---|---|
| insufficient_evidence | Insufficient evidence | Fewer than two independently timed answers. A response under a quarter of the benchmark, missing timing, hints or uncertainty cannot establish independent mastery. |
| weak | Emerging understanding | Below 50% accuracy with at least two independent errors. Three independent errors in a reliable session can confirm a gap. The underlying cause still needs verification. |
| developing | Developing understanding | Some understanding, with insufficient accuracy, consistency or transfer for mastery. |
| mastered | Demonstrated mastery | Both raw and independent accuracy meet the threshold. At least one independent correct response applies or examines an idea at medium difficulty or higher, plus variation in level or skill or at least three independent successes. The session must pass timing checks. |

Rechecks use unused items. An adaptive bank recheck requires at least three eligible items across the target topics. If stock is exhausted, the API returns 409 before closing any current test. Add approved variants for that topic. A gap closes in progress tracking only after a qualifying reassessment with at least three independent responses for that concept. Previous reports retain their original scores.

## Validation limits

- A suggested Bloom tag comes from the existing cognitive category, independently of difficulty. A teacher should check it against the actual task. Choosing a multiple-choice answer alone cannot directly demonstrate creative production.
- Duplicate checks normalize text. Repeated numeric templates are a heuristic. Equivalent reasoning expressed in different words can still need teacher review.
- Thresholds use the curriculum default, generally 75%, until explicit mastery ratings exist for at least 30 other learners in the same school, grade, subject and concept. Only sufficient independent samples with transfer evidence qualify. The latest qualifying sample per learner is used. The newest third is held out. Both partitions require at least three examples of each label. The threshold changes only if a candidate between 70% and 90% improves on the default in training and on held-out data. Historical gap-only votes do not count.
- These are initial decision rules. Simulation tests check behaviour. They cannot establish accuracy with real students. Review teacher disagreement, question quality and the availability of fresh items before making instructional decisions.

## Release

Migration 0014_question_objectives adds two nullable columns to questions. Existing questions and approvals stay in place. Standard backend startup applies the upgrade with AUTO_MIGRATE enabled. Check /health/assessment after deployment. The new UI accepts legacy reports without Bloom fields. Student diagnostic clients should treat per-question difficulty, current_level and level_path as absent. Practice continues to show difficulty.
