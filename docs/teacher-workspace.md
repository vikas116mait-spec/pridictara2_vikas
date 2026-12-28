# Predictara teacher workspace

## Setup and release

1. Back up the database. From PREDICTARA-BACKEND, run `alembic upgrade head` with the deployment database configured. Revision `0011_teacher_workspace` adds four nullable columns and `0012_teacher_validation` adds a nullable staff-only comparison record. Non-serverless hosts with AUTO_MIGRATE enabled also run this on startup.
2. Deploy the API before the web client. Check that `GET /health/assessment` returns HTTP 200 and that teachers can see Today, Classes and Question bank. Keep the API and client versions together. The scoped assignment endpoint prevents an older API from silently ignoring selected recipients.
3. Existing assignments remain class-wide. No students or teachers are assigned automatically. Weekly summaries start off for every class.
4. On a persistent API host the worker checks on startup and hourly. On a serverless host schedule `python -m app.services.weekly_summaries` from PREDICTARA-BACKEND against the same database on Monday after 00:00 India time. It can run again during that week. Each eligible class and student gets one in-app message for the previous Monday through Sunday. There is no email or WhatsApp delivery from this job.

## Admin setup and enrolment

1. In **Admin → Users**, create teacher and student accounts. Creating an account or matching a grade and section grants no teacher access.
2. In **Classes → New class**, create a separate class for each subject and section. For example, use **6A Mathematics** and **6A Science**. Select a teacher for each. The same teacher can take several subjects or sections. Select that teacher in each applicable class. Subject options come from the chapters available for the chosen grade.
3. Open each class and use **Add students**. Students in the same school and grade can also enter the join code on **Home**. Enrol a student separately in each subject. Excel imports match a unique class name. A new class created by an import starts as unassigned Mathematics. Create classes for other subjects before importing.
4. In **Classes → Student and teacher directory**, check **No Maths teacher** and **No Science teacher**. Review existing assignments, especially legacy mixed-subject teachers or unassigned classes. Use **Edit** to transfer a class. Existing membership and work stay with the class. Transferring a class or removing a student changes its join code.
5. Revision `0013_teacher_subject` recognises an existing database version without changing accounts or rosters. Access is derived from class assignments, regardless of any legacy teacher subject field. No existing student is enrolled automatically. Access follows current membership, including past reports for that grade and subject. A teacher losing their last matching enrolment loses that access immediately.

## Teacher workflow

- **Today** opens with the first assigned class when available. Switch classes or select **All my classes**. Teachers without assigned classes have empty rosters and review queues.
- **Classes → My students** lists enrolled students in the teacher’s own classes. Class work, progress reports and reviews follow subject and grade. Parent messages go to the school. Teachers can see parent replies for their enrolled students and their own outgoing messages.
- **Question bank** lets a teacher solve a question before seeing the key. Review the rationale and approve, correct or hold it. Holding a question excludes it from future bank tests. Already issued tests keep their original questions and keys. The bank can include pre-approved samples.
- **Classes → Set work** can target the whole current class or named students. A selected assignment appears only to the named students while enrolled. Completion requires a later submission covering the assigned chapter, topic or exact set of chapters. Existing lesson completion also counts.
- **Curriculum graph → Student progress** overlays the latest result for each topic. Arrows show prerequisite order. Grey means unassessed or limited evidence. Student status is separate from content verification.
- **Class analytics → Recent interventions** shows the baseline, any teacher-entered outcome and the first later assessment with sufficient evidence on the same topic. A change is observational and may have other causes.
- **Classes → Weekly parent summaries** is optional. Only linked families with released reports for that grade and subject receive a message. Release must occur after both enrolment and opt-in. Turning it off stops future summaries.

## Student and family workflow

**Skill check** offers One chapter, Choose chapters and All chapters for one subject at a time. The latter uses the current textbook. Older editions remain available in Choose chapters. The 20-question limit allows one or more questions per selected chapter. Mixed targets 6 easy, 8 medium and 6 hard when stock permits. Difficulty choices without full chapter coverage are unavailable. Combined tests use the standard format. Adaptive tests remain available for a chapter or topic.

The report separates answers by chapter. Skipped questions are excluded from accuracy. The confidence label describes the amount of usable evidence. It is a heuristic, separate from the percentage of questions answered correctly. A short test can indicate a topic to revisit without establishing mastery of an entire chapter.

For staff and family comparisons, the app uses the current matching roster and peers' latest matching result up to that report date. A missing roster produces a labelled school-grade benchmark. More than one matching class suppresses the comparison. At least three peers are needed. Questions can differ between tests on the same topic or chapter set.

## Assessment checks and retakes

- A student earns credit for each correct answer. Time and changes of mind do not add marks. The report uses the same quarter-of-benchmark threshold throughout. Unsure and untimed responses stay outside the pace calculation. With at least five timed answers, 40% or more very quick responses trigger a recheck prompt. This flags uncertainty about the result without inferring intent.
- A topic score shows accuracy on this attempt. The confidence label counts distinct question IDs across this attempt and the last ten reports in the same grade and subject. Prior doubtful sessions are excluded. An independent answer has a recorded time at least a quarter of its benchmark and uses no hint or unsure choice. With at least two independent answers now, three distinct items give preliminary evidence, five give moderate evidence and eight over two or more tests give higher confidence. A doubtful attempt stays limited. These bands have not been calibrated against teacher judgements.
- In the report, use **Recheck this topic** for a targeted retake. The review queue and reports use teacher review and retake evidence separately. Weekly and class analytics keep a gap open until a later explicit retake meets the topic threshold overall and across at least three independent answers. The retake must have sufficient evidence. Practice completion, a teacher note or a developing result cannot close a measured gap. A later weak result reopens it.
- Score changes compare the same grade, subject and chapter, chapter set or topic. Question difficulty can vary. Use these changes as a classroom signal. The test forms have not been statistically equated.
- The question bank checks for duplicate numeric answers, supported two-operand arithmetic and selected shapes and dimensions. This includes checking a triangle's base and height against the other two sides. Teachers still review unsupported wording, diagrams, conversions and multi-step reasoning. Held items must be corrected before approval. Graded records keep the original score and key. Reports flag detectable issues in saved question snapshots.

## Checking diagnosis quality

1. From **Teacher → Review queue**, select a class or use the school-wide view. Reports are ordered oldest first while pending. Priority review appears one day after the deadline in the staff queue, including the administrator view. This is an in-app reminder.
2. Use **Check answers first** before reading the diagnosis. For each topic, select a likely gap, no clear gap, or a request for more evidence. Use the last choice for missing or ambiguous evidence. Save once to reveal the comparison. Release is a separate decision.
3. Agreement counts matches divided by comparable topic decisions. Predictara compares weak against the teacher's gap choice, and developing or on-track against no clear gap. Either side asking for more evidence excludes that decision. The dashboard reports the denominator, exclusions and number of reports. The comparison covers the topic flags, not the factual accuracy of generated prose.
4. For an independent audit, sample across teachers, subjects, difficulties and outcomes. Have teachers judge before opening the report elsewhere. Check disagreements and missed gaps as well as matches. Keep an unseen sample for the next release and record results by group. A high agreement percentage alone cannot establish an overall educational rating.
