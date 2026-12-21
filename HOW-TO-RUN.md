# How to run Predictara

Everything is started from the project folder:

```bash
cd path/to/this/project
```

## Start

| Command | Database | Use it for |
|---|---|---|
| `./dev.sh` | Live Supabase (from `PREDICTARA-BACKEND/.env`) | Real use — data is saved for everyone |
| `./dev.sh local` | Local demo file (`PREDICTARA-BACKEND/predictara.db`) | Trying things out safely |

Then open **http://localhost:3000** (API docs: http://localhost:8000/docs).
The first run installs everything automatically and takes a few minutes.

## Sign in

- **Live:** `admin@predictara.edu`, with the admin password you were given (change it after signing in).
- **Local:** sign in with a demo account from the [README](README.md#demo-accounts) (e.g. `alex.johnson@predictara.edu`). Password: `Predictara@123`.

## Stop

- Press **Ctrl+C** in the terminal running `./dev.sh`, or
- run `./dev.sh stop` from any terminal (for example, if you closed that terminal).

## Switch between live and local

```bash
./dev.sh stop
./dev.sh local      # or ./dev.sh for live
```

## If something goes wrong

| Message | Meaning | Fix |
|---|---|---|
| `Port 8000/3000 is already in use` / `Address already in use` / `Found another Vite dev process` | Predictara is already running | Open http://localhost:3000, or `./dev.sh stop` and start again |
| Login page says "Cannot reach the server" | The backend isn't running | Start with `./dev.sh` (not `npm run dev` on its own) |
| Login fails for an existing user | Their account predates secure passwords | Admin → Users → key icon → set a new password |

Don't run `npm run dev` or `uvicorn` separately while `./dev.sh` is running — they use the same ports.
