# Predictara Backend

FastAPI backend for the Predictara AI Academic Intelligence Platform. It runs a 10-stage learning pipeline:
learning evidence → concept graph → cognitive diagnosis → risk prediction → prescription → recovery path →
delivery → impact → reports (Google Gemini) → teacher moderation.

## Quick start (local)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # then set JWT_SECRET (and optional API keys)
uvicorn app.main:app --reload --port 8000
```

On startup the app applies database migrations and seeds reference data. With `SEED_DEMO_DATA=true` it
also creates demo accounts (password: `DEMO_USER_PASSWORD`, default `Predictara@123`):

| Role | Email |
|---|---|
| Student | `alex.johnson@predictara.edu` |
| Teacher | `sarah.davis@predictara.edu` |
| Admin | `admin@predictara.edu` |
| Parent (linked to Alex) | `parent@predictara.edu` |

- API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

## Configuration

See [.env.example](.env.example). The values that matter:

| Variable | Required | Notes |
|---|---|---|
| `JWT_SECRET` | In production | Signs login tokens. Without it, development uses a random secret per run. |
| `DATABASE_URL` | No | Defaults to SQLite. Use the Supabase/PostgreSQL URL in production. |
| `GEMINI_API_KEY` | No | Reports, AI tutor and rough-work reading. Without it, templates and offline hints are used. |
| `CORS_ORIGINS` | No | Comma-separated frontend origins. |
| `SEED_DEMO_DATA` | No | Set to `false` in production. |
| `WHATSAPP_ENABLED` | No | `false`. On hold; see *Classes, set work and parent messages*. |

## Authentication

1. `POST /api/v1/auth/login` with `{"email", "password"}` returns a user object with a `token`.
2. Send `Authorization: Bearer <token>` on every other request.

See [Platform operations](../docs/platform.md) for the owner setup and migration.
School admins create school users, link parents and assign subject classes. A school code is
required for self-registration when more than one school exists.

| Who | Can access |
|---|---|
| Student | Own assessments, reports, dashboard, modules |
| Parent | Linked children's reports and dashboards (student and parent sections) |
| Teacher | Assigned classes, enrolled student work in their subjects, school question bank |
| School Admin | Own school accounts, classes, reports and moderator settings |
| Super Admin | Schools, school administrators, school comparison, directory, shared question bank and AI usage |

## Assessment flow (answers are graded on the server)

1. Preview test lengths with `GET /api/v1/diagnostic/bank-options?chapter_id=CH06_PER`.
   Start with `GET /api/v1/diagnostic/generate?chapter_id=CH06_PER&difficulty=mixed`.
   The server rechecks eligibility and returns a `session_id`, the difficulty counts and questions **without answers**.
   The other difficulty values are `easy`, `medium`, `hard` and `advanced`. For a single topic,
   use `mode=concept&concept_id=PER-01` in place of the chapter parameter.
2. The student answers. `POST /api/v1/pipeline/evaluate` with:
   ```json
   {"session_id": "...", "evidence_list": [{"question_id": "...", "selected_option_id": "...", "time_spent_seconds": 42, "answer_changes": 0}]}
   ```
3. The response contains `graded_items` (the correct option for each question), the diagnosis, the plan and the reports.
   A session can only be submitted once.

Practice questions work the same way: `POST /api/v1/practice/attempt` grades the answer and returns feedback.
Any `is_correct` sent by a client is ignored.

- A wrong first try (`try_number: 1`) returns `can_retry: true` and a `cue` (the misconception behind the chosen
  option, or a general prompt), but **not** the correct option, rationale or steps. Try 2 always reveals them.
- Each attempt is saved with `try_number` and `help_level`: `on_own`, `after_hint` (a hint was used, or this is
  the second try) or `after_solution` (the client sends `help: "solution"` for a similar question after the
  worked solution).
- `POST /api/v1/practice/hint` returns the first solution step (or a general first step) for "I'm not sure".
- `GET /api/v1/practice/similar/{question_id}?exclude=a,b` returns another practice question on the same
  concept, same difficulty first; 404 if there is none.
- `GET /modules/catalog` includes `help_record` per concept: right answers on own / after a hint / after a
  solution, and the last date of each.

In tests, the option id `__unsure__` means "I'm not sure": it is graded wrong, shown as "I'm not sure" in the
report, and counted in `evidence_summary.unsure_count`. The client also sends `hint_used` per question;
reports count both under `cognitive_profile.help`.

## Adaptive diagnostics

For a bank test send `{"chapter_id":"CH06_PER","difficulty":"mixed"}` to `POST /api/v1/diagnostic/adaptive/start`.
The response includes the first question. Each `POST .../{session_id}/answer`
returns the next. The selector checks independent performance, hints, uncertainty, revisions,
response times and direct prerequisite relationships. Student responses omit the item difficulty,
target and difficulty history. Teachers can inspect the reason for each choice after submission.
See [diagnostic engine](../docs/diagnostic-engine.md) for evidence rules and compatibility.
`POST .../{session_id}/finish` runs the full diagnosis. `GET .../{session_id}` resumes after a reload.

Options are shuffled and relabelled A–D every time a question is delivered, so the correct answer's position
carries no information.

## Analytics

| Endpoint | Who | What |
|---|---|---|
| `GET /analytics/student/{id}/progress` | the student, linked parent, staff | accuracy per assessment and a score series per concept |
| `GET /analytics/class/heatmap` | staff | latest mastery per student × concept |
| `GET /analytics/class/trends?weeks=8` | staff | weekly diagnostics, accuracy, practice and module completions |
| `GET /analytics/overview` | admin | users, reviews pending/overdue, AI engine status |

## Classes, set work and parent messages

**Classes.** Staff create classes (`POST /classes`); a teacher owns theirs, an admin can give a class to any teacher in
the school. Students join with a 6-character code (`POST /classes/join`, same school only) or are added by staff
(`GET /classes/{id}/candidates` lists who can be added). A class is only a filter: results stay with the student.
Analytics, the weekly report and the review queue take an optional `class_id`.

**Set work.** `POST /classes/{id}/assignments` with `kind` `skill_check` (a chapter or one topic) or `lesson` (one topic),
an optional due date and note. Nothing is ticked by hand: a skill check is done once the student finishes one on that
chapter or topic after it was set; a lesson is done once the module is completed. `GET /student/assignments` is the
student's list; `GET /classes/{id}` gives staff a roster and who has finished what.

**Messages.** One conversation per student, shared by the student's linked parents and the school's staff (students
don't see it). Staff write to one student's parents, a whole class (`POST /messages/class/{id}`), or send a progress
update (`POST /messages/progress`) written from the last 7 days: practice, lessons, the latest *reviewed* report and
set work still to do. Unreviewed reports are never quoted. Parents reply in the same conversation.

**WhatsApp (on hold).** `app/services/notify.py` sends a teacher's message to parents who added a number and said yes
(`PUT /messages/contact`), using the WhatsApp Cloud API with an approved template that has one text parameter. It
runs only when `WHATSAPP_ENABLED=true` and `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` and
`WHATSAPP_TEMPLATE_NAME` are set. Until then each message records `{"whatsapp": "off"}` and nothing leaves the server.

## Family codes, sign-in tabs and Excel import

**Family codes.** Every student has an 8-character code (shown as `ABCD-EFGH`, made when first asked for). A parent signs
up with it (`POST /auth/register` with `family_code`, which makes a PARENT account in the child's school and links it)
or adds another child to an existing account (`POST /parent/link-child`). This works even with open sign-up turned off,
because the code itself is the permission. The student sees their code (Me > For my parents); staff see it in the class
list and can replace it (`POST /family/code/{id}/reset`, parents already linked stay linked). Wrong codes are limited
to `FAMILY_CODE_MAX_FAILURES` (10) an hour per address, and one child can have at most 4 parent accounts.

**Sign-in tabs.** The sign-in page has Student / Teacher / Parent / Admin tabs. Picking one never signs anyone in; the
login sends `role`, and after the password is checked the server refuses an account of another role (403).

**Excel import.** `POST /admin/import/students` (admin only, multipart `file`, `dry_run`) reads .xlsx or .csv: Student
name and Grade are required; Section, Class name, Student email, Parent name, Parent email and Parent phone are optional
(the template from `GET /import/template` explains each). `dry_run=true` checks every row and saves nothing; then the
same file with `dry_run=false` makes the accounts. Students without an email get a login ID such as `aarav.s4821` (never
containing `@`) and a password like `mango-4821`; classes are found by name or made; parent accounts are made or reused
and linked. A student with the same email, or the same name, grade and section, is reused, so uploading twice makes no
duplicates. Passwords are returned once, in that response only.

## Hindi

The frontend sends `X-Language: hi` when a student or parent has chosen Hindi. The tutor then replies in Hindi, and new
test questions are written in Hindi (measured: 19 of 20 written, about 40 s; slots not filled in time use saved
questions). Saved questions, topic names and server messages stay in English (the frontend translates the common ones).

## How the diagnosis is worded and scored

- A topic's status follows its answers: under half right is *weak*, half or more is *partly understood*, and
  *mastered* also needs the speed-and-steadiness score to reach the topic's threshold. With fewer than 4 answers a
  gap is called *likely*, never *confirmed*. Confidence grows with the number of answers and their agreement.
- The risk level is the share of tested topics that are weak (building blocks count more), blended with the
  overall score, so it does not rise just because more topics were tested.
- The practice path always puts a step before any step that builds on it.
- The written reports get the actual wrong answers (question, choice, what the choice suggests) and what the student
  said they find hard, and return `key_findings` (patterns across topics, each with the question numbers it rests
  on, kept only if those answers really were wrong). Without Gemini, the most common kind of mistake is used when it
  recurs. Stored in `evidence_summary.key_findings`.
- `cognitive_profile.session_quality` counts answers given in under a quarter of the expected time; when that is 40%
  or more of the answers, the report suggests a short recheck before a long practice path.
- `GET /report/{id}` includes `coverage` for chapter tests: how many of the chapter's topics were tested and which
  were not. A first test on a chapter takes every other topic, so it spans the whole chapter.
- A wrong answer given in under a quarter of the expected time counts as a *possible guess* (`IMPULSIVE_GUESS`),
  whatever option was picked: in the mistake counts, the topic's main error and the fallback finding. The AI is told
  which answers were very quick, and a misconception finding that rests only on very quick answers is dropped.
- `cognitive_profile.measures` judges the student on eight separate things, each 0-100 with the counts behind it
  (`null` when there are too few answers): *effort* (answers with time to read), *trying* (right among those),
  *basics*, *reasoning* (apply, reason, many-step), *harder* questions, *consistency* (easier right before harder;
  low means patchy basics or guessing), *self_correction* (changed answers that ended right) and *honesty* (of the
  questions not known, how many were marked "I'm not sure"). See app/services/cognitive.py. The teaching plan
  receives them too.
- Class 6 cross-chapter links that named the wrong topics are corrected in the graph file and, at startup, in
  existing databases (app/data/graph_fixes.py); links a teacher has edited are left alone.

## Class comparison and the teaching plan

`GET /report/{id}` adds `class_comparison` for teachers and parents (not for the student): classmates in the same
school, class level and subject, each one's latest report up to this one. It gives `average`, `above_share` (the
share of classmates who scored lower) and per-concept averages, and only when at least 3 classmates count
(`MIN_PEERS` in app/api/reports.py).

`POST /report/{id}/focus-plan` (teachers and parents; students get 403) sends the report's evidence to Gemini
(app/services/focus_plan.py): concept scores, the wrong answers with what each suggests, speed, help used and the
class average, with the first name only. The answer is held to a JSON schema; topics not in the report are dropped.
It is cached per report and language for `GEMINI_REPORT_CACHE_DAYS`. With `cached_only=true` it never calls
Gemini, so opening a report costs nothing. Parents get the summary, the topics, a strength and a home tip.

## Follow-ups: check a finding, teach, recheck a week later

When a report says, for example, that a student mixes up perimeter and area, a teacher can start a follow-up
(app/api/followups.py, app/services/activities.py, content in app/data/activities/*.json, English and Hindi):

1. **Check**: two short questions, no hints. All right → the lesson is skipped.
2. **Learn**: a worked example with a drawing, then guided questions (a cue after a wrong try, the solution after
   two; hints recorded as help).
3. **Try alone**: one question and the student's reason. 4. **Think back**: a tip in their own words.
5. **One week later**: one new question from a pool, no hints. The teacher can open it early (recorded as early).

All questions are multiple choice and marked on the server. Each wrong option names the rubric checks it fails
(right measure, right working, right unit), so the rubric fills itself in; the teacher can change it, record a
verdict on the finding (confirmed, changed, not seen; "not seen" stops the loop) and close it. The outcome is
*secure* (right a week later with every check met), *improving* or *not yet*.

| Endpoint | Who | What |
|---|---|---|
| `GET /followups/activities?concept_id=` | staff | activities that can check a topic's finding |
| `POST /followups` | staff | start one per student (`student_ids`, `activity_id`, optional `concept_id`, `report_id`); an open one is skipped |
| `GET /followups/queue?class_id=` | staff | needs a check (latest report shows the finding, no follow-up since), to give a verdict, recheck open, to review, closed |
| `GET /followups/{id}` | student, staff, parent | the loop; unanswered questions never carry their key; parents get the summary only |
| `POST /followups/{id}/answer` | the student | `item_id`, `option_id` or `text`, `explanation`, `used_hint`; only the current question |
| `POST /followups/{id}/review` | staff | `verdict`, `note` (staff only), `rubric`, `close` |
| `POST /followups/{id}/unlock-recheck` | staff | open the recheck before the week is up |
| `GET /followups/mine`, `GET /followups/student/{id}` | student / staff, parent | lists, newest first |

`GET /report/{id}` lists the follow-ups started from that report (`followups`) for staff and parents. A new activity
is a new JSON file in app/data/activities with the same shape; `applies_to` lists the topics it checks.

## Curriculum files and the learning profile

- `app/data/curriculum/*.json` hold one book each (Grade 6 Science; Grade 7 Mathematics, new and old book;
  Grade 7 Science): `{"chapters": [...], "records": [...]}`. The seed adds what is missing at every start and
  replaces a chapter's untouched "Introduction to ..." placeholder topic with the real first topic. Old-book
  Grade 7 chapters are renamed "... (old book)" and listed after the new book (`graph.chapter_order`).
- `python -m scripts.check_curriculum [CHAPTER ...]` checks those files and `app/data/sample_questions/`
  (format, ids, links, at least 5 topics, 18 questions and 2 test questions per topic) without a database.
- `GET /report/{id}` returns `cognitive_profile` (see `app/services/cognitive.py`): results by kind of
  thinking and difficulty, speed against each question's expected time, answer changes, first and second
  half, mistake types and the score trend in the subject. Nothing extra is stored.

## AI tutor

`POST /api/v1/tutor/ask` with `{"message", "concept_id"?, "question_id"?, "selected_option_id"?, "history"?}`.
While a question belongs to an unfinished assessment the model is never given the answer, so it can only
hint. After the student has answered, it explains the correct answer. Without a Gemini key it falls back to
deterministic hints. Limited to `TUTOR_MAX_MESSAGES` per `TUTOR_WINDOW_SECONDS` per user.

## Security notes

- Login is throttled: `LOGIN_MAX_FAILURES` failures per email (and `LOGIN_MAX_FAILURES_PER_IP` per IP) in
  `LOGIN_WINDOW_SECONDS` returns `429` with `Retry-After`. Counters are in memory, per process.
- Staff and admins tied to a school only see that school's students. Students join a school with
  `school_code` at registration (or automatically when only one school exists).
- While a report awaits teacher review, students and parents see scores and the recovery plan but not the
  written report.

## LLM usage (Gemini)

All Gemini traffic goes through one gateway (`app/services/gemini_service.py`). Measured with a real key:

| Action | API calls |
|---|---|
| Diagnostic (new pattern) | 1: all four reports |
| Diagnostic with handwritten rough-work photos | 1: reports + reading every photo in the same request |
| Diagnostic with a pattern seen before (any student) | 0: shared report cache, name filled in afterwards |
| AI tutor message | 1; the same first question from anyone: 0 (cached); follow-ups in a conversation: 1 |
| Starting a bank test | 0 |
| Starting a legacy test with new questions (`AI_FRESH_QUESTIONS=true`) | 4: two batches, each written and then checked |
| Grading, diagnosis, choosing the next adaptive question, practice, recommendations, analytics | 0: plain Python |

Built-in savings: thinking disabled (`GEMINI_THINKING_BUDGET=0`), JSON schema on structured output, shared
database cache (no student names stored), daily quota counted in the database across all workers, cooldown
after repeated failures. `GET /api/v1/ai/usage` (admin) shows calls, cache hits, tokens and latency per feature
and how many assessments today's remaining quota covers.

### Legacy clients without a difficulty parameter

The student app sends `difficulty` on every new test and retake. That path uses verified bank questions
even when `AI_FRESH_QUESTIONS=true`. Older clients can omit the field to use the legacy generator.
With `AI_FRESH_QUESTIONS=true` and available quota, the legacy generator requests new questions for that
one student (`build_test_prompt` in `app/services/ai_content.py`). The prompt gives each slot of the 20-question
blueprint its topic, what the kind of question and the difficulty mean, the topic's known misconceptions from the
curriculum graph (so wrong options match real mistakes) and how this student did on that topic last time. It
asks for different numbers and settings for each student and lists recently used questions so none repeat.

The answer format makes the model write the question, solve it (`working`), commit to the `answer`, and only
then write the options. A question is thrown away if its own answer is not the option it marked correct, if two
options are the same value, or if a second, blind Gemini pass solves it differently. Slots that fail are filled
from saved approved questions. Measured: about 31 seconds for 20 questions, 4 calls per test; in two real runs
all 38 questions came through with correct answer keys.

## Database migrations

Migrations live in [alembic/versions](alembic/versions) and run automatically on startup (`AUTO_MIGRATE=true`).
A database created by older versions of this app is detected and adopted automatically.
Migrations `0006` (classes, members, assignments, messages, read markers, contact numbers) and `0007` (family codes) only add new tables. `0008` adds two nullable columns to `practice_attempts` (`try_number`, `help_level`). `0009` adds the `followups`
table only.

```bash
alembic upgrade head                                   # apply manually
alembic revision --autogenerate -m "describe change"   # after changing app/models/db_models.py
python -m app.core.init_db                             # re-run seeding manually
```

## Development

```bash
pytest          # tests use a temporary SQLite database; no API keys needed
ruff check .    # lint
```

CI runs both on every push and pull request.

## Project layout

```
app/
  main.py              app setup, CORS, health check
  api/                 routes: auth, assessment, reports, moderator, curriculum, learning, teacher, ai
  api/deps.py          authentication and role checks
  core/                config, database, security (bcrypt/JWT), migrations, seeding
  models/              SQLAlchemy tables and Pydantic schemas
  services/            pipeline engine, question bank and grading, adaptive tests, Gemini, AI content drafting, curriculum graph
  data/                seed concepts, questions and the Class 6 curriculum graph
alembic/               database migrations
tests/                 test suite
```

## Deployment (Render or similar)

- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Set `ENVIRONMENT=production`, `JWT_SECRET`, `DATABASE_URL`, `CORS_ORIGINS` and `SEED_DEMO_DATA=false`.
- The `/api/...` route prefix is a deprecated alias of `/api/v1/...`; move clients to `/api/v1`.
