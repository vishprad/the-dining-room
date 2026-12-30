# The Dining Room

Offline restaurant hackathon prototype: customer ordering, live recipe inventory, rule-based meal recommendations, station-aware kitchen scheduling and demo GST billing.

## Run on Windows

From the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/t/4` for the customer and `http://127.0.0.1:8000/staff` for staff. For a private hotspot demo, follow the protected LAN instructions below. Dependencies must be installed before going offline.

## Protected LAN demo

The default password-free demo is loopback-only. Before allowing phone access, set a strong staff password in the same PowerShell session (do not commit or share it) and run one server worker:

```powershell
$env:RESTAURANT_STAFF_PASSWORD = Read-Host "Staff password" -MaskInput
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 0.0.0.0 --port 8000
```

Open `/staff` and sign in as `staff` with that password. Customer phones open `/t/4` (or their table number); their signed browser session only accesses orders they place. Staff sessions are signed, HTTP-only, same-site, expire in 8 hours and reset when the server restarts. Use a private trusted hotspot and HTTPS for production; plain HTTP does not protect credentials or cookies in transit. The QR table number is not proof of physical presence. Rate limiting, production-grade account management, TLS and deployment hardening are not implemented. Staff can reset demo data; do not use this with real payment or customer data. Orders placed before protected mode lack a customer session and remain visible to staff only.

## Integrated frontend (Vishwa, commit 242e27f)

Customer and staff pages retain the latest team layout. The staff order board renders real task-level kitchen scheduling: recommended start, station occupancy, ETA, course finish gap, +5 minute delay and individual ready controls. The server transitions a fully finished course to Ready; staff then marks it Served. Both screens poll every two seconds. Disconnection is visible; isolated mock mode is opt-in via `?mock=1` only and does not communicate with the live backend.

## Demo

The Operations Copilot adds live estimated wait times on the customer menu (one serving, assuming immediate acceptance), a staff inventory forecast based on the previous 30 minutes of net reservations, and a read-only kitchen what-if panel. The **Operations Copilot** panel is visible on the staff dashboard, and can be reopened from the Copilot navigation link. Model up to ten additional orders, a temporary pause on a station's new work, or an extra delay on an actively cooking dish. The panel uses the live scheduler against copied task data; it does not place orders or modify stock. Forecasts extrapolate recent demand for 60 minutes, flag limited data, and do not pretend to know future demand when no history exists. What-if workload does not validate ingredient availability. All estimates are conditional, not guaranteed service times.

1. Customer asks for a spicy vegetarian dish, then orders Paneer Tikka as course 1 and Paneer Butter Masala with two Butter Roti as course 2.
2. Staff accepts the order. Only course 1 enters the preparation plan. Start it, mark ready, then served.
3. Customer releases course 2. The stove starts curry now and tandoor suggests roti in 11 minutes, aiming for simultaneous estimated finishes.
4. Start curry and report a five-minute delay. Roti's suggested start changes. Add another table's stove order to show station contention.
5. Staff can start waiting items early when physically free, but cannot start another task on a full station. Mark all items ready, serve the course, then view the bill and record it paid.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The customer and staff JavaScript event-handler smoke test checks live ETA changes, recommendations, disconnection/recovery, forecast, read-only what-if, scheduling and billing using a real FastAPI TestClient and temporary SQLite database without opening a network port. Run from the project root with Node and the Python environment:

```powershell
$env:TEST_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
node tests/staff-live-smoke.cjs
```

See `CONTRACT.md` for the shared API, `KITCHEN_API.md` for the new scheduler controls, and `DEMO.md` for the original team demo script (use item-level kitchen controls instead of old course-level preparation controls).

## Limits

The recommender and scheduling engine are rule-based, not trained ML. Menu recipes, allergens, preparation durations, batch sizes, tax and station capacity are sample assumptions; confirm real allergies with staff. The billing feature records a demo payment, not a real payment transaction. Protected LAN mode provides basic staff authentication and browser-session order isolation; it is not production-grade authorization. The staff reset endpoint is destructive to demo data. Run on a trusted local network only. No database is committed.
