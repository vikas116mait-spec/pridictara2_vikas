# Predictara

**Find the gap. Fix the gap. Prove the progress.**

Predictara is an academic diagnostic platform for schools. A student takes a short, no-marks diagnostic;
Predictara works out *which concepts* are weak and *which earlier concepts are causing it*, builds a
personal recovery path of short learning modules, and then measures whether the gap actually closed.
Teachers see the same picture for the whole class and review what is sent to students and parents.

This repository contains the whole product: a FastAPI backend, a React web app, the curriculum data and
the requirement documents it was built from.

![Starting a diagnostic](docs/screenshots/onboarding.png)

---

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Demo accounts](#demo-accounts)
- [Repository layout](#repository-layout)
- [Configuration](#configuration)
- [The learning pipeline](#the-learning-pipeline)
- [Curriculum and question content](#curriculum-and-question-content)
- [API overview](#api-overview)
- [Security model](#security-model)
- [Testing and code quality](#testing-and-code-quality)
- [Deployment](#deployment)
- [Current status and known limits](#current-status-and-known-limits)
- [Troubleshooting](#troubleshooting)
- [Further documentation](#further-documentation)

---

## What it does

| Role | What they get |
|---|---|
| **Student** | A diagnostic that is explicitly *not an exam*: pick a grade, subject and chapter (or one topic), or start work their teacher set, then take either a full diagnostic (up to 20 questions) or an adaptive one that asks one question at a time. Every question is a real, checked question: there are no filler questions. The result shows mastery concept by concept, the evidence behind each judgement, which prerequisite is holding a concept back, and a step-by-step recovery path. Each step opens a learning module with an explanation, worked examples taken from the student's own test, four levels of practice with instant feedback, and a printable worksheet. An AI tutor gives hints during a test and full explanations afterwards. A class join code and a "From your teacher" list of set work with due dates, ticked off automatically. The app and the AI tutor support **Hindi**. Bank questions retain their stored language. |
| **Teacher** | Classes: a roster with each student's latest score, a join code, and set work (a skill check on a chapter or topic, or a lesson) that ticks itself off and shows who hasn't finished. Messages to parents, one by one or to a whole class, and one-click progress updates written from each student's last week. A review queue for reports before they reach students and parents. Class analytics with a mastery heatmap, weekly trends, recurring mistake patterns, likely misconceptions, module effectiveness (mastery before and after), and a list of students who need support. An intervention log whose outcome is measured automatically from the student's next diagnostic. A printable weekly progress report. A curriculum browser with a graph view, an editor, and a place to attach videos and activities to any concept. |
| **Parent** | An overview of linked children, their reports once a teacher has approved them, and a Messages page with teachers' notes and progress updates that they can reply to. WhatsApp delivery is built but switched off for now. Parents sign themselves up with their child's **family code**, and can add more children the same way. The parent screens are also in Hindi. |
| **Admin** | School overview, user management, **adding a whole school from an Excel sheet** (students, classes, parents, logins to hand out), parent–student links, moderation settings, AI usage and quota. |

Also: dark mode, a mobile layout, a chart/table toggle on every chart, and status always shown with an
icon and a label, never colour alone.

| Weekly progress report | Curriculum graph |
|---|---|
| ![Weekly report](docs/screenshots/weekly.png) | ![Curriculum graph](docs/screenshots/curriculum.png) |

*Screenshots use the built-in demo accounts and demo data.*

---

## How it works

```mermaid
flowchart LR
    S[Student / Parent / Teacher / Admin] --> F[React web app<br/>Vite · Tailwind · Recharts]
    F -- "REST /api/v1 · JWT" --> B[FastAPI backend]
    B --> P[Pipeline engine<br/>grading · diagnosis · prescription]
    B --> G[Curriculum graph<br/>concepts · prerequisites · misconceptions]
    B --> D[(SQLite locally<br/>PostgreSQL / Supabase in production)]
    B -. "optional" .-> L[Google Gemini<br/>test questions · written reports · tutor · rough-work reading]
```

The important design decisions:

- **Answers are graded on the server.** The browser never receives the correct option before the test is
  submitted, and anything a client claims about correctness is ignored.
- **Diagnosis is plain, deterministic Python.** Grading, mastery scoring, prerequisite tracing, risk and the
  recovery path need no AI and no API key. The student app selects questions from the database.
  Gemini can help with reports, tutoring and photos of handwritten work.
- **The curriculum is a graph, not a list.** Every concept knows what it depends on, which misconceptions
  are typical, and what intervention helps. The diagnosis and the recovery path are both read off that graph.
- **A teacher stays in the loop.** Saved question content and written reports can be held until a teacher
  approves them. Bank tests require verified questions. Startup can mark sample questions verified automatically.

---

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS 4, React Router 7, Recharts 3 |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2, Alembic |
| Database | SQLite for local development, PostgreSQL (Supabase) for production |
| Auth | bcrypt password hashes, JWT bearer tokens, role-based access |
| AI (optional) | Google Gemini through a single rate-limited, cached gateway |
| Quality | pytest (141 tests), ruff, oxlint, TypeScript project build, GitHub Actions CI |

---

## Quick start

**You need:** Python 3.12+, Node.js 20+, and a Unix-like shell (Linux, macOS or WSL).

```bash
git clone https://github.com/vikas116mait-spec/pridictara2_vikas.git
cd pridictara2_vikas
./dev.sh local
```

Then open **http://localhost:3000**. The first run creates the Python environment, installs both apps and
takes a few minutes.

`./dev.sh local` uses a local SQLite file with demo accounts, so it needs no configuration, no database
and no API key.

| Command | What it does |
|---|---|
| `./dev.sh local` | Runs both apps against a local demo database. Safe for trying things out. |
| `./dev.sh` | Runs both apps against the database in `PREDICTARA-BACKEND/.env` (your real one). |
| `./dev.sh stop` | Stops a running Predictara. |

- Web app: http://localhost:3000
- Interactive API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

The server loads and approves the Class 6 and 7 sample questions by itself at startup (see *Sample questions*
below), so every Class 6 and 7 chapter can be tested straight away, with or without a Gemini key.

---

## Demo accounts

Available only when `SEED_DEMO_DATA=true` (the default for `./dev.sh local`). The password for all of them
is `Predictara@123`; type the email and password on the login page.

| Role | Email |
|---|---|
| Student | `alex.johnson@predictara.edu` |
| Teacher | `sarah.davis@predictara.edu` |
| Parent (linked to Alex) | `parent@predictara.edu` |
| Admin | `admin@predictara.edu` |

A good first tour: sign in as the student, take the Grade 6 Mathematics *Fractions* diagnostic, read the
report, open a module from the recovery path, then sign in as the teacher and open Class analytics,
Weekly report and Curriculum graph.

> Never enable demo accounts in production. Set `SEED_DEMO_DATA=false`.

---

## Repository layout

```
.
├── dev.sh                    one command to run both apps
├── HOW-TO-RUN.md             short run guide for non-developers
├── docs/                     requirement documents and curriculum source files
├── PREDICTARA-BACKEND/
│   ├── app/
│   │   ├── main.py           app setup, CORS, health check
│   │   ├── api/              routes: auth, assessment, adaptive, reports, learning,
│   │   │                     teacher, analytics, curriculum, moderator, tutor, ai
│   │   ├── core/             settings, database, security, migrations, seeding, rate limits
│   │   ├── models/           SQLAlchemy tables and Pydantic schemas
│   │   ├── services/         pipeline engine, diagnostic generator, question bank,
│   │   │                     adaptive engine, curriculum graph, Gemini gateway, AI content
│   │   └── data/             seed data, Class 6 curriculum graph, sample questions
│   ├── alembic/              database migrations
│   ├── scripts/              load_sample_questions
│   └── tests/                pytest suite
└── PREDICTARA-FRONTEND/
    └── src/
        ├── lib/              API client, auth context, hooks, types
        ├── components/       UI kit, layout, charts, question card, AI tutor
        └── pages/            auth, student, parent, teacher/, admin/
```

---

## Configuration

The backend reads `PREDICTARA-BACKEND/.env`. Copy
[`.env.example`](PREDICTARA-BACKEND/.env.example), which documents every setting. The ones that matter:

| Variable | Needed | Purpose |
|---|---|---|
| `ENVIRONMENT` | Production | `development` or `production`. Production refuses to start without `JWT_SECRET`. |
| `JWT_SECRET` | Production | Signs login tokens. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. |
| `DATABASE_URL` | Production | Defaults to local SQLite. Use your PostgreSQL / Supabase connection string in production. |
| `CORS_ORIGINS` | Production | Comma-separated list of frontend origins allowed to call the API. |
| `SEED_DEMO_DATA` | — | `true` creates the demo accounts. Set to `false` in production. |
| `AUTO_MIGRATE` | — | Applies database migrations on startup. |
| `GEMINI_API_KEY` | Optional | Enables AI-written reports, the AI tutor and rough-work reading. |
| `GEMINI_MAX_CALLS_PER_DAY` | Optional | Daily cap on Gemini calls (default 150). |
| `OFFERED_CLASSES` | — | Classes the app offers, comma-separated (default `6,7`). Chapters of other classes stay in the database but are hidden everywhere, and sign-up, profiles, classes and imports refuse other classes. Keep `src/lib/classes.ts` in the frontend in step. |
| `LOAD_SAMPLE_QUESTIONS` | — | `true` (default): at startup, the sample questions of the offered classes that the bank lacks are added. |
| `APPROVE_SAMPLE_QUESTIONS` | — | `true` (default): those sample questions are approved, and ones still waiting as drafts too (each answer key was confirmed by a separate blind solve). A question a teacher held back stays held back. `false`: they wait for a teacher. |
| `AI_QUESTIONS_REQUIRE_REVIEW` | — | `true` (default): draft questions (AI-written ones, from *Draft questions*) are used only after a teacher approves them. |
| `MIN_REAL_QUESTIONS_PER_TEST` | — | Fewest real questions a chapter test may have (default 8); with fewer, the student is told the chapter isn't ready. |
| `MIN_TOPIC_TEST_QUESTIONS` | — | The same for a one-topic test (default 5). |
| `WHATSAPP_ENABLED` | — | `false` (default). On hold: when `true` with the `WHATSAPP_*` settings, parent messages also go out on WhatsApp. |

The frontend has one setting, `VITE_API_URL`: the backend's address for production builds. Leave it empty
in development, where Vite forwards `/api` to `http://localhost:8000`.

Secrets live only in `.env`, which is git-ignored. Never commit it.

---

## The learning pipeline

Every submitted diagnostic runs through the same stages:

```mermaid
flowchart LR
    A[1 Learning evidence] --> B[2 Concept graph]
    B --> C[3 Cognitive diagnosis]
    C --> D[4 Risk prediction]
    D --> E[5 Prescription]
    E --> F[6 Recovery path]
    F --> G[7 Delivery]
    G --> H[8 Impact]
    H --> I[9 Reports]
    I --> J[10 Teacher moderation]
```

1. **Learning evidence.** For each question: the answer, the *first* choice before any change of mind, the
   time taken and the number of answer changes. A student can also write what they find tricky, and attach
   a photo of rough work.
2. **Concept graph.** Each question is tied to a concept, and each concept to its prerequisites.
3. **Cognitive diagnosis.** Each concept is classed as mastered, developing, weak or "more evidence
   needed". A weak concept is linked to the prerequisite that is not yet secure, and likely misconceptions
   are raised only after repeated errors.
4. **Risk prediction.** An overall risk level and the later topics the current gaps will block.
5. **Prescription.** Which modules to do, with a reason for each.
6. **Recovery path.** Ordered so foundations come before the topics that depend on them.
7. **Delivery.** Learning modules: explanation, worked examples, practice at four difficulty levels,
   common slips, teacher-attached videos and activities, and a printable worksheet. Practice follows a fixed
   routine: a wrong first answer gets a hint (the usual slip behind that answer) and a second try; a second
   wrong answer shows the worked solution and offers a similar question to try alone. Every right answer is
   saved as *on your own*, *after a hint* or *after seeing how*, and the lesson shows that record.
   Tests and practice have an **"I'm not sure"** choice: it counts as wrong but is recorded as "not sure"
   rather than a guess, and in practice it shows the first step of the solution.
8. **Impact.** A retake re-tests the same concepts. Predictara reports the mastery change, flags gaps that
   are *still open after practice*, adds a small number of step-back modules, and tells the teacher.
9. **Reports.** Separate written reports for the student, parent and teacher, plus a **learning profile**
   worked out from the answers: results by kind of thinking (building blocks, remember, apply, reason, think
   deeper) and by difficulty; speed against the expected time (quick and right, slow but right, too quick and
   wrong, slow and wrong); answer changes (wrong to right, right to wrong); first half against second half of
   the test; help used (right on their own, right with a hint, "not sure"); types of mistakes; the score trend in the subject; and up to five plain-language takeaways. The
   report can be printed or saved as a PDF.
   Teachers and parents also get a **Where to focus** section: the topics to take first (gaps that block later
   topics and gaps still open after practice come first), with what the wrong answers show, a first classroom
   move, a chart of topic scores against the **class average** (only when at least 3 classmates took the same
   subject, averages only), and a question-by-question chart of time against the expected time. A **Make a
   teaching plan** button asks Gemini for a plan from that evidence: per topic a concrete classroom move, a
   check question with its answer and the minutes, plus questions to ask the student and a tip for home.
   Parents see a shorter version without the classroom moves. One call per report, cached for 30 days.
10. **Teacher moderation.** Reports can wait in a review queue, with a deadline, before release.

### Bank-based skill checks

Select **Start a skill check**, a chapter and **Mixed**, **Easy**, **Medium**, **Hard** or **Advanced**.
Use **More choices** for one topic or an adaptive test. Retakes and adaptive tests use a mixed pool.
The student app shows the available length of each test before starting.

- A mixed test targets 6 easy, 8 medium, 4 hard and 2 advanced questions. If one level runs short,
  other levels fill the remaining places. Single-level tests keep the requested level.
- A test contains up to 20 different questions. The defaults require 8 for a chapter and 5 for a topic.
  Practice questions, drafts, held items and records without verification are excluded.
- Diagnostic screens hide item difficulty. The bank keeps the four levels separate.
- Adaptive tests collect evidence about individual concepts and choose the next task accordingly.
  [How the diagnostic engine works](docs/diagnostic-engine.md) explains selection, teacher review and rechecks.
- A verified sample may have been approved automatically. Set `APPROVE_SAMPLE_QUESTIONS=false`
  if you want teachers to review newly imported samples. Review existing approvals separately.

Deploy the backend first. The student app uses the bank counts endpoint and specifies `difficulty` on
every new test. Older clients that omit this parameter still use the original diagnostic generator.
Set `AI_FRESH_QUESTIONS=false` to disable new AI questions for those clients as well.

---

## Curriculum and question content

- **Curriculum graph.** Grade 6 Mathematics (NCERT *Ganita Prakash*) is modelled in full: concepts,
  prerequisite links, misconceptions, interventions and mastery rules. The source files are in
  [`docs/`](docs) and the loaded graph is in
  [`app/data/class6_knowledge_graph.json`](PREDICTARA-BACKEND/app/data/class6_knowledge_graph.json).
  Grade 6 Science and Grade 7 Mathematics and Science have 5–6 topics per chapter, with prerequisite links
  (including links back to Grade 6), a common mistake, a help idea and a mastery rule for each topic. They live
  in [`app/data/curriculum/`](PREDICTARA-BACKEND/app/data/curriculum), one file per book. Grade 7 Mathematics
  has the new *Ganita Prakash* book (15 chapters) and the old NCERT book (13 chapters, shown after it and
  marked "(old book)").
- **Classes offered.** Only Class 6 and Class 7 are offered (`OFFERED_CLASSES`). The Grade 5 and 8–10 chapters
  (one concept each) are still seeded and kept in the database, so old reports open, but no list, test,
  sign-up form or class set-up shows them.
- **Sample questions.** 4,592 multiple-choice questions across 104 chapters ship in
  [`app/data/sample_questions/`](PREDICTARA-BACKEND/app/data/sample_questions); 4,088 of them are on Class 6
  and 7 topics. Every Class 6 and 7 topic, Maths and Science, has at least 5 test questions (easy, two medium,
  hard, advanced) and one practice question per difficulty. Every answer key was confirmed by a separate checker
  who solved the question without seeing the key. At startup the server adds the offered classes' questions and
  **approves** them (`APPROVE_SAMPLE_QUESTIONS`); a question a teacher held back stays held back. The loader
  script (`python -m scripts.load_sample_questions`, with `--approve` to approve) does the same for any
  database. Re-running the loader adds new questions and moves a question whose
  topic changed in the file (matched by its text), keeping its id. `python -m scripts.check_curriculum` checks
  the curriculum and question files without a database.
- **Editing.** Teachers can add and edit concepts, links and questions in the curriculum editor, draft new
  content with AI (a second, independent AI pass checks each answer key), and attach video or activity
  links to a concept.
- **Real questions only.** Tests and practice never use made-up filler questions. A test is as long as the real
  questions allow (up to 20); a chapter needs at least 8, a single topic at least 5, or the student is told it isn't
  ready yet. Every way a question enters the bank (sample loader, AI, teacher editor) refuses one whose options
  include the same answer twice (such as 1/2 and 3/6).

---

## API overview

All routes are under `/api/v1`. The full, interactive reference is generated at
**http://localhost:8000/docs**. Log in with `POST /auth/login`, then send `Authorization: Bearer <token>`.

| Area | Main routes |
|---|---|
| Auth | `POST /auth/login`, `POST /auth/register`, `GET /auth/me`, user and parent-link management for admins |
| Diagnostics | `GET /onboarding/options`, `GET /diagnostic/bank-options`, `GET /diagnostic/generate`, `POST /pipeline/evaluate` |
| Adaptive | `POST /diagnostic/adaptive/start`, `POST /diagnostic/adaptive/{session_id}/answer`, `POST .../finish` |
| Learning | `GET /modules/catalog`, `GET /modules/worksheet/{concept_id}`, `POST /modules/complete`, `POST /practice/attempt`, `POST /practice/hint`, `GET /practice/similar/{question_id}` |
| Reports (AI) | `POST /report/{id}/focus-plan` (`?cached_only=true` never calls Gemini) |
| Teacher | `GET /teacher/analytics`, `GET /teacher/weekly-report`, `POST /teacher/interventions` (all take an optional `class_id`) |
| Classes | `GET/POST /classes`, `GET /classes/{id}`, `POST /classes/{id}/students`, `POST /classes/join`, `POST /classes/{id}/assignments`, `GET /student/assignments` |
| Family & import | `GET /family/code/{student_id}`, `POST /family/check`, `POST /parent/link-child`, `GET /import/template`, `POST /admin/import/students` |
| Messages | `GET /messages/threads`, `GET/POST /messages/thread/{student_id}`, `POST /messages/class/{class_id}`, `POST /messages/progress`, `GET/PUT /messages/contact` |
| Analytics | `GET /analytics/student/{id}/progress`, `GET /analytics/class/heatmap`, `GET /analytics/class/trends`, `GET /analytics/overview` |
| Curriculum | `GET /knowledge-graph/...` (staff only), `POST /knowledge-graph/concept/{concept_id}/resource` |
| AI | `POST /tutor/ask`, `GET /ai/usage` |

A diagnostic, end to end:

```bash
API=http://localhost:8000/api/v1
TOKEN=$(curl -s $API/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"alex.johnson@predictara.edu","password":"Predictara@123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')

# 1. Get a session and the questions (no answers are included)
curl -s "$API/diagnostic/generate?chapter_id=CH07_FRC&difficulty=mixed" -H "Authorization: Bearer $TOKEN"

# 2. Submit the answers; the response holds the grading, diagnosis and recovery path
curl -s $API/pipeline/evaluate -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"session_id":"<session_id>","evidence_list":[{"question_id":"<id>","selected_option_id":"<id>","time_spent_seconds":42,"answer_changes":0}]}'
```

More detail on each area is in the [backend README](PREDICTARA-BACKEND/README.md).

---

## Security model

- **Account hierarchy.** The platform owner (`SUPER_ADMIN`) creates schools and appoints school admins.
  Each `ADMIN` manages one school. Teachers see students through current class, grade and subject
  enrolments. Students access their own records and parents access linked children.
- **Setup and upgrades.** See [Platform operations](docs/platform.md) for first sign-in, legacy account
  handling, content ownership and written work.
- **Server-side grading:** answers are checked only against a session the server issued, and a session can
  be submitted once.
- **Curriculum graph is staff-only.** Students cannot read the graph, the misconception library or answer
  keys through the API.
- **Tutor cannot leak answers.** While a question belongs to an unfinished test, the AI is never given the
  correct answer, so it can only hint.
- **Login throttling** per email and per IP address, with a `429` response and `Retry-After`. The counts are
  kept in the database, so they hold across server instances and restarts.
- **Security headers.** The frontend sends a Content-Security-Policy that allows scripts only from the site
  itself (see the hosting note below); the API sends `nosniff` and a no-framing policy.
- **Passwords** are stored only as bcrypt hashes and cannot be read back; a forgotten password is reset by
  an admin.

---

## Testing and code quality

```bash
# Backend
cd PREDICTARA-BACKEND
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest            # Uses a temporary SQLite database and needs no API keys
ruff check .

# Frontend
cd PREDICTARA-FRONTEND
npm run build     # TypeScript check + production build
npm run lint
```

Each app folder also contains a GitHub Actions workflow file (`.github/workflows/ci.yml`). In this combined
repository those files sit inside the app folders, so GitHub does not run them automatically; move them to
a top-level `.github/workflows/` folder, with the working directory set, to enable CI here.

---

## Deployment

The two apps deploy separately.

**Backend** — any host that runs a Python web process (Render, Railway, Fly.io, a VM):

```
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Set `ENVIRONMENT=production`, `JWT_SECRET`, `DATABASE_URL`, `CORS_ORIGINS` and `SEED_DEMO_DATA=false`.

**Frontend** — any static host (Vercel, Netlify, Cloudflare Pages). Build with `npm run build`, set
`VITE_API_URL` to the backend's address at build time, and serve `dist/` with a fallback to `index.html`
so that deep links such as `/teacher/weekly` load.

The security policy in [`PREDICTARA-FRONTEND/vercel.json`](PREDICTARA-FRONTEND/vercel.json) lists the backend
address the browser may talk to (`connect-src`), currently `https://predictara-backend-q99i.onrender.com`. If
the backend moves, change that address there too, or the app cannot reach it. The Docker setup serves the
API from the same address, so it needs no change.

**Database** — PostgreSQL. With Supabase, use the *pooler* connection string rather than the direct one:
the direct address is IPv6-only and is unreachable from many networks and hosts.

### Running with Docker

The repository includes a Dockerfile for each app and a `docker-compose.yml` that runs both. A small web
server serves the frontend and forwards `/api` to the backend, so the whole product lives at one address.

```bash
cp docker.env.example docker.env      # then fill in JWT_SECRET, DATABASE_URL and GEMINI_API_KEY
docker compose up -d --build
```

Open **http://localhost:8080** (set `PORT` to change it). The same two images run on any container host
(Render, Railway, Google Cloud Run, a VPS). Put HTTPS in front with your host's proxy or a tool such as
Caddy. Unlike the serverless setup below, this has no request-time or upload-size limits, and migrations
run automatically at startup.

### Hosting on Vercel + Supabase

The repository is ready for this setup: two Vercel projects from the same GitHub repo, plus a Supabase database.

1. **Supabase.** Copy the *Transaction pooler* connection string (port 6543) from the dashboard's Connect page.
2. **Database schema.** From your computer, with `DATABASE_URL` set to that string, run `alembic upgrade head`
   inside `PREDICTARA-BACKEND`. On Vercel the app does not migrate or seed at startup, because startup
   repeats on every cold start.
3. **Backend project.** Import the repo in Vercel with *Root Directory* `PREDICTARA-BACKEND`. Set the
   environment variables `DATABASE_URL`, `JWT_SECRET`, `ENVIRONMENT=production`, `SEED_DEMO_DATA=false`,
   `CORS_ORIGINS` (the frontend's address) and, optionally, the `GEMINI_*` values.
   [`vercel.json`](PREDICTARA-BACKEND/vercel.json) and [`api/index.py`](PREDICTARA-BACKEND/api/index.py)
   serve the whole API as one function.
4. **Frontend project.** Import the same repo again with *Root Directory* `PREDICTARA-FRONTEND`, and set
   `VITE_API_URL` to the backend project's address.
5. **Check.** Open `<backend address>/health`, then sign in on the frontend.

Limits on Vercel: requests are capped at about 4.5 MB, so large rough-work photo uploads can be rejected;
a function may run for at most 60 seconds; and the tutor and AI rate limits apply per function instance
(login throttling and the daily AI cap are shared through the database).

---

## Current status and known limits

This is a working product build, not a finished commercial release. What to know:

- **Content depth varies.** Grade 6 Mathematics has the full concept graph; Grade 6 Science and Grade 7
  Mathematics and Science have 5–6 topics per chapter. (Grades 5 and 8–10 are hidden; see `OFFERED_CLASSES`.)
- **Sample questions are AI-checked, not teacher-checked.** They were written and then re-solved by a separate
  AI checker, and are approved automatically on that basis. A teacher can still hold any question back in the
  curriculum editor, or set `APPROVE_SAMPLE_QUESTIONS=false` to approve them by hand.
- **No built-in videos.** Modules show a video or activity only when a teacher has attached a link.
- **Module explanations are short** outside the hand-written fraction modules: they are assembled from the
  graph's learning objective, intervention and misconception text.
- **Mastery thresholds** start with the curriculum defaults. A school needs enough explicit, independent
  mastery ratings and better results on held-out students before calibration changes a threshold.
  Written rules from the curriculum remain guidance for teachers.
- **Rate limits are kept in memory**, per server process. Running several processes loosens them.
- **One curriculum per grade and subject** (NCERT) is available in the curriculum selector.
- **WhatsApp is on hold.** Parent messages are delivered in the app only. The WhatsApp code is in
  `app/services/notify.py` and starts working once `WHATSAPP_ENABLED=true` and the Meta account settings are added.
- **Hindi covers the student and parent screens**, the tutor and new test questions. Teacher and admin screens,
  topic names and saved questions stay in English.
- **Messages are checked when a page opens** (and every 2 minutes for the unread count), not pushed live.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Port 8000/3000 is already in use` | Predictara is already running | Open http://localhost:3000, or run `./dev.sh stop` and start again |
| Login page says it cannot reach the server | The backend is not running | Start with `./dev.sh`, not `npm run dev` on its own |
| Backend exits with `Network is unreachable` and an IPv6 address | The database address is IPv6-only and your network has no IPv6 | Use the Supabase pooler connection string in `DATABASE_URL`, or run `./dev.sh local` |
| "Invalid email or password" for a demo account | The app is running against the real database, or the browser autofilled an old password | Run `./dev.sh local`; type the password by hand |
| "This chapter doesn't have enough checked questions yet" | The chapter has too few approved questions (and Gemini is off or over its limit) | Class 6 and 7 chapters get approved sample questions at startup (`LOAD_SAMPLE_QUESTIONS`, `APPROVE_SAMPLE_QUESTIONS`); for other chapters, approve draft questions as a teacher |
| Login fails for an old account | The account predates secure password storage | An admin sets a new password under Admin → Users |

---

## Further documentation

- [HOW-TO-RUN.md](HOW-TO-RUN.md) — the short run guide.
- [Backend README](PREDICTARA-BACKEND/README.md) — authentication, assessment flow, analytics, AI usage, migrations.
- [Frontend README](PREDICTARA-FRONTEND/README.md) — features by role, build and layout.
- [docs/Final.docx](docs/Final.docx) — the product requirements this build follows.
- [docs/Predictara_Concept_Overview-1.pdf](docs/Predictara_Concept_Overview-1.pdf) — the concept overview.
- [docs/class6_math_cig.json](docs/class6_math_cig.json) — the Grade 6 Mathematics concept graph source.

No licence file is included yet. Until one is added, the code is not licensed for reuse.
