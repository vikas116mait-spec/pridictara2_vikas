# Predictara Frontend

React + TypeScript web app for the Predictara AI academic intelligence platform. It talks to the
[Predictara backend](../PREDICTARA-BACKEND) API.

## Features

| Role | What they get |
|---|---|
| **Student** | Dashboard with accuracy trend and concept mastery charts · adaptive (15–20 questions) or full (20 questions) diagnostics with keyboard shortcuts and per-question timing · detailed results with recovery path and answer review · practice modules with four difficulty levels and instant feedback · AI tutor that gives hints during tests and full explanations afterwards |
| **Parent** | Overview of linked children and their progress; reports once a teacher has approved them |
| **Teacher** | Review queue with SLA countdown and one-click approval · class analytics (mastery heatmap, weekly trends, mistake patterns, students needing support, intervention log) · curriculum graph browser with verification |
| **Admin** | School overview, AI engine status and live connection test, moderation settings, user management, parent–student links |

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

## Project layout

```
src/
  lib/          API client (token handling), auth context, hooks, types, formatting
  components/   UI kit, layout, charts, question card, AI tutor drawer, error boundary
  pages/        auth, student (dashboard, diagnostics, results, practice), parent, teacher/, admin/
```
