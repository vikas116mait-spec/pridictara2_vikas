# Predictara Frontend

React + TypeScript web app for the Predictara AI academic intelligence platform. It talks to the
[Predictara backend](../PREDICTARA-BACKEND) API.

## Features

| Role | What they get |
|---|---|
| **Student** | Kept simple and in plain words ("skill check", "lesson", "topic"): a home page with one "do this next" button, lessons, badges and levels, with charts folded under "See my progress" · a skill check from verified bank questions with Mixed, Easy, Medium, Hard or Advanced levels (topic and format under "More choices"), up to 20 questions · results that lead with the score and the path forward · guided lessons in three steps (learn, example, practice) with instant feedback · a bottom bar on phones · "From your teacher" set work with due dates and a class join code · "Your follow-ups": a short check, a lesson with a drawing if needed, one question alone, a tip in their own words, and one new question a week later · AI tutor that gives hints during tests and full explanations afterwards |
| **Parent** | Overview of linked children and their progress; reports once a teacher has approved them · Messages from teachers with replies, unread count in the menu · WhatsApp number and consent (marked "Coming soon") |
| **Teacher** | Follow-ups: "Check this finding" on a report topic, or pick students from "Needs a quick check" and send to all at once; see each answer with the student's reason, a rubric that fills itself in (change it if the working shows otherwise), give a verdict, open the recheck early, close · report learning profile judged on eight measures (time to read, right when taking time, basics, reasoning, harder questions, steady pattern, fixing own mistakes, saying when unsure) · Classes (roster with scores, join code, add students, set work and see who hasn't finished) · Messages to parents, one by one or a whole class, and one-click progress updates · class filter on the review queue, analytics and weekly report · Review queue with SLA countdown and one-click approval · draft questions reviewed one at a time (keys A approve, H hold back, S skip) · class analytics (mastery heatmap, weekly trends, mistake patterns, students needing support, intervention log) · curriculum graph browser with verification |
| **Admin** | School overview, AI engine status and live connection test, moderation settings, user management, parent–student links |
| **Super Admin** | Manage schools and their administrators, compare results and review activity. Use **Super Admin login** below the four roles on the login page. See the [setup instructions](../docs/platform.md). |

Also: dark mode, mobile layout, chart/table toggle on every chart (accessible without hovering),
status shown with icon + label (never colour alone), route-level code splitting.

## Run locally

Start the backend first (see its README; it serves on port 8000), then:

```bash
npm install
npm run dev        # http://localhost:3000
```

In development Vite proxies `/api` to `http://localhost:8000` (override with `BACKEND_URL=...`), so no
CORS setup is needed. Sign in with a demo account listed in the root README (password `Predictara@123`).

## Build & deploy

```bash
npm run build      # outputs dist/
```

Set `VITE_API_URL` to the backend origin at build time (e.g. `https://api.example.com`) and add the
frontend's origin to the backend's `CORS_ORIGINS`. Serve `dist/` with SPA fallback to `index.html`
(Vercel and Netlify do this by default).

## English and Hindi

Text is written in English in the code and wrapped in `t('...')` (from `useT()` in `src/lib/i18n.ts`). The Hindi is in
`src/locales/hi/*.ts`, keyed by the exact English text; a missing key simply shows English. Students and parents get
the English / हिंदी switch (sign-in pages and menu); teacher and admin screens stay English.

## Project layout

```
src/
  lib/          API client (token handling), auth context, hooks, types, formatting
  components/   UI kit, layout, charts, question card, AI tutor drawer, error boundary
  locales/hi/   Hindi text, keyed by the English
  pages/        auth, student (dashboard, diagnostics, results, practice), parent, messages, teacher/ (incl. classes), admin/
```
