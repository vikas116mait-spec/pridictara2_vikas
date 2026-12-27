# Predictara teacher workspace

## Setup and release

1. Back up the database. From PREDICTARA-BACKEND, run `alembic upgrade head` with the deployment database configured. Revision `0011_teacher_workspace` adds four nullable columns. Non-serverless hosts with AUTO_MIGRATE enabled also run this on startup.
2. Deploy the API before the web client. Verify that teachers can see Today, Classes and Question bank. Keep the API and client versions together. The scoped assignment endpoint prevents an older API from silently ignoring selected recipients.
3. Existing assignments remain class-wide. No students or teachers are assigned automatically. Weekly summaries start off for every class.
4. On a persistent API host the worker checks on startup and hourly. On a serverless host schedule `python -m app.services.weekly_summaries` from PREDICTARA-BACKEND against the same database on Monday after 00:00 India time. It can run again during that week. Each eligible class and student gets one in-app message for the previous Monday through Sunday. There is no email or WhatsApp delivery from this job.

## Teacher workflow

- **Today** opens with the teacher's first class when available. Switch classes or choose all school students. Review the oldest overdue reports, follow-ups and outstanding work. School-wide views follow the existing staff permissions.
- **Classes → Student and teacher directory** lists the actual memberships and teacher names. Filter by My students or No teacher assigned. Create a class, then use Add students or its join code. An administrator can change the teacher.
- **Question bank** lets a teacher solve a question before seeing the key. Review the rationale and approve, correct or hold it. Holding a question excludes it from future bank tests. Already issued tests keep their original questions and keys. The bank can include pre-approved samples.
- **Classes → Set work** can target the whole current class or named students. A selected assignment appears only to the named students while enrolled. Completion requires a later submission covering the assigned chapter, topic or exact set of chapters. Existing lesson completion also counts.
- **Curriculum graph → Student progress** overlays the latest result for each topic. Arrows show prerequisite order. Grey means unassessed or limited evidence. Student status is separate from content verification.
- **Class analytics → Recent interventions** shows the baseline, any teacher-entered outcome and the first later assessment with sufficient evidence on the same topic. A change is observational and may have other causes.
- **Classes → Weekly parent summaries** is optional. Only linked families with released reports for that grade and subject receive a message. Release must occur after both enrolment and opt-in. Turning it off stops future summaries.

## Student and family workflow

**Skill check** offers One chapter, Choose chapters and All chapters for one subject at a time. The latter uses the current textbook. Older editions remain available in Choose chapters. The 20-question limit allows one or more questions per selected chapter. Mixed targets 6 easy, 8 medium and 6 hard when stock permits. Difficulty choices without full chapter coverage are unavailable. Combined tests use the standard format. Adaptive tests remain available for a chapter or topic.

The report separates answers by chapter. Skipped questions are excluded from accuracy. Limited, moderate and higher confidence describe how much consistent evidence supports the finding. They are heuristic labels. A short test can indicate a topic to revisit without establishing mastery of an entire chapter.

For staff and family comparisons, the app uses the current matching roster and peers' latest matching result up to that report date. A missing roster produces a labelled school-grade benchmark. More than one matching class suppresses the comparison. At least three peers are needed. Questions can differ between tests on the same topic or chapter set.
