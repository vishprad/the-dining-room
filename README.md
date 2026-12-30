# The Dining Room — Spice Route

Offline restaurant hackathon prototype: customer ordering, live recipe inventory, rule-based meal recommendations, station-aware kitchen scheduling and demo GST billing.

## Run on Windows

From the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/t/4` for the customer and `http://127.0.0.1:8000/staff` for staff. For a private hotspot demo, bind to `0.0.0.0` and open the laptop's LAN address on the phone; verify firewall/network access beforehand. Dependencies must be installed before going offline.

## Integrated frontend (Vishwa, commit 242e27f)

Customer and staff pages retain the latest team layout. The staff order board renders real task-level kitchen scheduling: recommended start, station occupancy, ETA, course finish gap, +5 minute delay and individual ready controls. The server transitions a fully finished course to Ready; staff then marks it Served. Both screens poll every two seconds. Disconnection is visible; isolated mock mode is opt-in via `?mock=1` only and does not communicate with the live backend.

## Demo

1. Customer asks for a spicy vegetarian dish, then orders Paneer Tikka as course 1 and Paneer Butter Masala with two Butter Roti as course 2.
2. Staff accepts the order. Only course 1 enters the preparation plan. Start it, mark ready, then served.
3. Customer releases course 2. The stove starts curry now and tandoor suggests roti in 11 minutes, aiming for simultaneous estimated finishes.
4. Start curry and report a five-minute delay. Roti's suggested start changes. Add another table's stove order to show station contention.
5. Staff can start waiting items early when physically free, but cannot start another task on a full station. Mark all items ready, serve the course, then view the bill and record it paid.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The staff JavaScript event-handler smoke test uses a real FastAPI TestClient and temporary SQLite database without opening a network port. Run from the project root with Node and the Python environment:

```powershell
$env:TEST_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
node tests/staff-live-smoke.cjs
```

See `CONTRACT.md` for the shared API, `KITCHEN_API.md` for the new scheduler controls, and `DEMO.md` for the original team demo script (use item-level kitchen controls instead of old course-level preparation controls).

## Limits

The recommender and scheduling engine are rule-based, not trained ML. Menu recipes, allergens, preparation durations, batch sizes, tax and station capacity are sample assumptions; confirm real allergies with staff. The billing feature records a demo payment, not a real payment transaction. No authentication or production authorization is implemented; the reset endpoint is destructive to demo data. Run on a trusted local network only. No database is committed.
