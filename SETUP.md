# TripPilot: set it up on a new PC, step by step

TripPilot is an autonomous travel planner: you say where, when and for how much, and it finds flights, hotels and places,
builds a day-by-day itinerary, shows it to you, lets you change the flight or hotel, and books it in a **sandbox** (test
mode, no real money) when you press **Book**.

This file is the short, copy-and-paste version. Everything here is for **Windows 10/11 + PowerShell**. macOS and Linux
equivalents are in [section 11](#11-macos-and-linux). The long guide is [docs/SETUP.md](docs/SETUP.md).

**What is in the zip:** all the code, the tests, the docs and the `.env` file with the API keys.
**What is not:** the Python virtual environment (`.venv`) and the Node packages (`node_modules`). You create those on the new
PC in steps 3 and 4, which takes a few minutes.

---

## 1. Install the four programs (once per PC)

Open **PowerShell** and run these. Each one may show a Windows permission prompt: approve it.

```powershell
winget install --exact --id Python.Python.3.14        # Python 3.14 (the version the project was built and tested on)
winget install --exact --id OpenJS.NodeJS --version 24.10.0   # Node.js 24 (the project was built on 24; 20 or newer should also work)
winget install --exact --id MongoDB.Server            # MongoDB Community Server 9.x, installed as a Windows service
winget install --exact --id MongoDB.Compass.Full      # MongoDB Compass: the window to look at the data (optional)
```

Close PowerShell and open a new one so the new programs are found. Check them:

```powershell
py -3.14 --version          # Python 3.14.x
node --version              # v20 or newer
Get-Service MongoDB         # Status should be Running
```

If `winget` is missing, download the installers instead: <https://www.python.org/downloads/>, <https://nodejs.org/>,
<https://www.mongodb.com/try/download/community> (choose "Install MongoDB as a Service") and
<https://www.mongodb.com/try/download/compass>.

If `Get-Service MongoDB` says it is stopped, start it from an **administrator** PowerShell:

```powershell
Start-Service MongoDB
```

---

## 2. Unzip the project

Unzip `TripPilot.zip` somewhere with a short path, for example `C:\TripPilot`, then:

```powershell
cd C:\TripPilot
Get-ChildItem -Recurse | Unblock-File       # Windows marks files from a zip as "downloaded"; this lets the scripts run
```

Every command below is run from this folder (the one that contains `SETUP.md` and `requirements.txt`).

---

## 3. Backend: create the Python environment and install the requirements

```powershell
py -3.14 -m venv .venv                              # 1) create a new virtual environment in .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt     # 2) install every Python requirement
```

You do not need to "activate" the environment: all commands below call `.\.venv\Scripts\python.exe` directly.

---

## 4. Frontend: install the Node packages

```powershell
cd frontend
npm ci                      # installs exactly the versions in package-lock.json
cd ..
```

---

## 5. Configuration (`.env`)

The `.env` file is already in the zip, with working **sandbox/test** keys, so you do not have to change anything to run.
It is read from the project root. The settings that matter:

| Setting | Value in `.env` | What it is |
|---|---|---|
| `MONGODB_URL` | `mongodb://localhost:27017` | where MongoDB is |
| `MONGODB_PREFIX` | `tp` | names the three databases: `tp_users`, `tp_travel`, `tp_planner` |
| `GROQ_API_KEY` | your key | the language model (two calls per trip) |
| `JWT_SECRET` | 32+ characters | signs the sign-in tokens |
| `SERPAPI_API_KEY` | your key | real Google Flights prices (free plan: 250 searches a month) |
| `DUFFEL_API_TOKEN` | `duffel_test_...` | flight booking, **test mode** |
| `LITEAPI_API_KEY` | `sand_...` | hotel search and booking, **sandbox** |
| `GEOAPIFY_API_KEY` | your key | restaurants and sights |
| `REVIEW_BEFORE_BOOKING` | `true` | the plan is shown first and nothing is booked until you press Book |
| `TRAVEL_SANDBOX_ONLY` | `true` | refuses to book unless both booking keys are test keys. Leave it on |

If your `.env` is ever missing: `Copy-Item .env.example .env`, then fill in `GROQ_API_KEY` and `JWT_SECRET`. Make a secret with:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

> **Keep this zip private.** `.env` holds your API keys. Anyone who has the zip can use them and spend your free quotas.
> Change the keys before you deploy or share the project publicly.

---

## 6. MongoDB: connection details

TripPilot needs a **local standalone MongoDB**. No username, no password, no replica set.

| | |
|---|---|
| **Connection string** | `mongodb://localhost:27017` |
| Host / port | `localhost` / `27017` |
| Username / password | none (authentication is off) |
| Databases it creates | `tp_users`, `tp_travel`, `tp_planner` |
| Test databases (pytest only, dropped after every run) | `tp_test_users`, `tp_test_travel`, `tp_test_planner` |

**To look at the data in MongoDB Compass:** open Compass, paste `mongodb://localhost:27017` into the connection box, press
**Connect**, then open the three databases:

| Database | Collections | What is in it |
|---|---|---|
| `tp_users` | `users`, `sessions`, `login_attempts`, `audit_log` | accounts, one session per signed-in device, the sign-in lock, the security and booking trail |
| `tp_travel` | `destinations`, `provider_cache`, `trips`, `itineraries`, `bookings` | the 45 cities, cached provider answers, each trip, its plan, its flight and hotel bookings |
| `tp_planner` | `runs`, `run_steps` | one record per planning run and one per step of its 8 steps (timings and notes only) |

Nothing about the AI model (names, prompts, tokens) is ever stored. Details with example documents: [docs/DATABASE.md](docs/DATABASE.md).

---

## 7. Create the databases and the demo accounts

```powershell
.\.venv\Scripts\python.exe -m scripts.init_db
```

Safe to run any number of times. It creates the 3 databases with their 11 collections and indexes, adds the 45 destinations
and creates three demo accounts:

| Account | Email | Password |
|---|---|---|
| Traveller | `demo@trippilot.app` | `AgentFlowDemo2026` |
| Traveller | `student@trippilot.app` | `AgentFlowDemo2026` |
| Admin | `admin@trippilot.app` | `AgentFlowAdmin2026` |

You can also register your own account on the sign-up page.

---

## 8. Run it

### The easy way: one command

```powershell
.\scripts\start.ps1
```

It checks MongoDB, the environment and the packages, creates the databases, starts the API on port 8000 and the website on
port 5173, waits until both answer, and prints the addresses. If PowerShell refuses to run the script, run this once in the
same window and try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### The manual way: two terminals

Terminal 1 (the API):

```powershell
cd C:\TripPilot
.\.venv\Scripts\python.exe -m uvicorn agentflow.api.main:app --host 127.0.0.1 --port 8000 --reload
```

Terminal 2 (the website):

```powershell
cd C:\TripPilot\frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

### Open it

| What | Address |
|---|---|
| **The app** | <http://127.0.0.1:5173> |
| API health check | <http://127.0.0.1:8000/health/ready> (should show `"status":"ready"` and all three databases ready) |
| API documentation | <http://127.0.0.1:8000/docs> |

Sign in with `demo@trippilot.app` / `AgentFlowDemo2026`.

### Stop it

```powershell
.\scripts\stop.ps1                # stops what start.ps1 started (MongoDB keeps running)
```

If you used the manual way, press `Ctrl+C` in each terminal.

---

## 9. Try it: plan, change, book

1. On the **Plan** page fill in From, To, dates, travellers and budget (or press **Try Delhi to Goa**).
2. Pick a **Travel style**: **Cheapest** (the lowest fare and the lowest-priced hotel), **Budget-friendly** (the default) or
   **Luxury** (the best flight and hotel your budget allows).
3. Press **Plan my trip** and watch the 8 steps run (about 10 to 60 seconds).
4. Read the whole itinerary. Nothing is booked yet. Use **Change flight** or **Change hotel** to pick another option (the
   totals update at once), or **Regenerate itinerary** for a fresh plan.
5. Press **Book this trip** and confirm. The flight is booked in the Duffel test mode and the hotel in the LiteAPI sandbox. You
   get real confirmation references, and **no money moves**.
6. **Download PDF** gives you the itinerary as a file.

---

## 10. Tests and other useful commands (all optional)

```powershell
# Backend tests: about 2,284 tests, 4 to 8 minutes. Needs MongoDB running. No network, no API quota used.
.\.venv\Scripts\python.exe -m pytest

# Frontend unit tests: 747 tests
cd frontend; npm test; cd ..

# Browser tests: a real browser against a real copy of the app with fake providers (about 9 minutes)
cd frontend; npx playwright install chromium; npm run test:e2e; cd ..

# Build the website for production
cd frontend; npm run build; cd ..

# Check that each travel provider answers (makes a few real calls)
.\.venv\Scripts\python.exe -m scripts.travel_contract_check

# Wipe the three databases and start again (asks you to type the prefix first)
.\.venv\Scripts\python.exe -m scripts.init_db --drop
```

---

## 11. macOS and Linux

Install Python 3.14, Node 20+ and MongoDB Community 9.x (`brew tap mongodb/brew && brew install mongodb-community` on macOS),
start MongoDB, then:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci)
.venv/bin/python -m scripts.init_db
.venv/bin/python -m uvicorn agentflow.api.main:app --host 127.0.0.1 --port 8000 --reload     # terminal 1
(cd frontend && npm run dev -- --host 127.0.0.1 --port 5173)                                   # terminal 2
```

`scripts/start.ps1` and `stop.ps1` are Windows-only. Everything else is identical.

---

## 12. When something goes wrong

| What you see | What to do |
|---|---|
| `py` is not recognised | Python is not installed, or this PowerShell was opened before the install. Close it, open a new one, or run `winget install --exact --id Python.Python.3.14`. |
| `pip` starts compiling things, or fails | You are on a Python older than 3.14. Check `py -3.14 --version`; create the venv with exactly that. |
| Script is "not digitally signed" or blocked | `Get-ChildItem -Recurse \| Unblock-File`, and `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in the same window. |
| `/health/ready` shows `"mongodb": false`, or the API cannot start | MongoDB is not running. `Start-Service MongoDB` from an administrator PowerShell, then `Test-NetConnection localhost -Port 27017`. |
| The app refuses to start: "GROQ_API_KEY" or "JWT_SECRET" | `.env` is missing or empty in the project root. See step 5. |
| Port 8000 or 5173 is already in use | `.\scripts\stop.ps1`, or start with `.\scripts\start.ps1 -ApiPort 8001 -UiPort 5174`. |
| You are signed out on every page reload | `COOKIE_SECURE` must be `false` in `.env` when you use `http://` (it is by default). |
| "Booking was refused" | The sandbox safety rule: both booking keys must be test keys (`duffel_test_...` and `sand_...`). Do not turn `TRAVEL_SANDBOX_ONLY` off. |
| Flights are missing from a plan | The SerpApi free quota (250 searches a month) may be used up. The plan still completes and says so. Searches are cached for 12 hours. |
| A style or layout change does not show | Stop and restart the website (`npm run dev`). |

Logs from `start.ps1` are in the `logs` folder (`api.log` and `web.log`).

---

## 13. Where things are

| Folder | What it holds |
|---|---|
| `agentflow/` | the backend: the API, the 8-step planner, the travel providers, the booking safety rules, the database layer |
| `frontend/` | the website (React + TypeScript): `src/` is the app, `e2e/` the browser tests |
| `scripts/` | `start.ps1`, `stop.ps1`, `init_db.py`, seed and check scripts |
| `tests/` | the backend tests |
| `docs/` | the guides: `PROJECT_REFERENCE.md` (everything about the project, for the presentation), `DATABASE.md`, `ARCHITECTURE.md`, `API_KEYS.md`, `TRAVEL_CONTRACT.md`, `FRONTEND.md` |
| `.env` | the configuration and keys (private) |
