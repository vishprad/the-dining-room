# Bundals × New LJ Hackathon: Restaurant Track Plan (team of 3)

## Context
Three students (one from AI/ML, strong in Python) are building a restaurant MVP on **Wed 30 Dec 2026**. The goal is a connected customer ↔ staff product that works reliably live, has one memorable feature, and that every member can defend in a solo interview. This plan replaces all earlier versions. It's based on the official page as I read it today and on the team's full context brief.

---

## A. Verified requirements (I read https://bundals.com/lj-hackathon on 30 Dec 2026)

**What the page actually states:**
- The event is "Bundal's Hackathon", Wednesday 30 December 2026. Tracks: Clinics (11 teams), **Restaurants (12 teams)**, Real estate (10), Tutor (1).
- **Schedule:**
  - 8:30 check-in (name and ID), with the briefing at 8:50.
  - **9:00 start: "Build your MVP and submit it by 2:45."** Judges visit at **11:30 and 2:00**.
  - 12:00–12:30 lunch.
  - **2:45: stop building, then "Show your product to the judges in 3 minutes."**
  - **3:25: solo interviews, for shortlisted students only, 9 minutes each.** The page's tagline for them is "Why did you build it this way?"
  - Results at 4:00; prizes and certificates at 4:10; finish at 4:30. There's a "Bundal's Master Builders" section (not yet revealed) and a hiring note ("Send your resume").

**What the page does NOT state (as of today):**
- **There's no list of restaurant-track features.** Your earlier brief mentioned Tables, KOT/orders, Menu, Kitchen screen, Billing, Stock and AI; the current page shows none of them. Treat that list as *possibly outdated, unverified guidance*. It's still a good signal of what judges expect to see.
- There are no judging criteria, team-size rules, rules on pre-written code or AI tools, internet or API rules, submission format, or reservation requirements.

**Questions for the 8:50 briefing:**
1. Is a **3-person team** allowed? (Your team changed size, so confirm your registration covers it.)
2. What does the restaurant track require? Is the earlier list (Tables, KOT, Menu, Kitchen screen, Billing, Stock, AI) still the expectation?
3. "For Tables, do you expect advance customer reservations, or is managing table availability and status enough?"
4. What are the judging criteria and their weights?
5. Are boilerplate code, pre-downloaded models and AI coding assistants allowed? Are external APIs allowed?
6. How do we submit (repo link, deployed URL, video)? Is the demo on our own laptop, and is a projector or HDMI available? Is there venue Wi-Fi?

## B. Honest critique
- **Strong:** the *connected* flow. Most of the 12 restaurant teams will build separate screens. A single order that visibly moves stock, alerts and status is your strongest base.
- **Too common:** a "chatbot that recommends dishes", QR menus and order dashboards. Judges will see several of each. A chat box alone isn't a differentiator; *what it knows* is.
- **Unnecessary for the MVP:**
  - a landing page with restaurant info
  - images
  - auth/login (not required on the page; use separate routes)
  - payments
  - the interactive floor plan
  - forecasting. Forecasting needs weeks of order history you don't have, so a "forecast" built on fake data would get demolished in the interview.
- **Too ambitious:** a free-form LLM picking dishes (it hallucinates and ignores stock) or reservations *plus* a floor plan *plus* a conversational assistant.
- **Missing from your brief:**
  - an explicit **order state machine**
  - **idempotency** (protection against double submits)
  - the **point at which stock is deducted**
  - a **reset script** for repeatable demos
  - a **kitchen view** (it was in the earlier list)
  - a **decision log** for "Why did you build it this way?"
- **Is the connected flow distinctive enough?** Not on its own. Inventory → alerts is standard POS behaviour. It becomes distinctive when stock directly drives what the **AI recommends** and when a feature solves a sharper service problem (see C).

## C. Project direction and standout feature
**Concept:** "A restaurant system where the menu, the AI waiter and the kitchen share one live state, so customers are only offered what can actually be cooked, and their meal arrives in the right rhythm."

- **Primary users:** dine-in customers (on a phone at the table) and staff (manager/kitchen on a laptop).
- **The problem:** customers order dishes that turn out to be finished, and courses arrive out of sync (mains collide with starters, rotis go cold). Staff pass "bring the mains later" by word of mouth.

**Standout options compared:**

| Option | Real problem | Effort | AI/rules | Demo clarity | Risk | Verdict |
|---|---|---|---|---|---|---|
| **1. Stock-aware recommender** (never suggests unavailable dishes; offers a substitute when one sells out) | Disappointment and wasted staff time | Low (falls out of the core) | Rules + light ML | High ("watch it disappear") | Low | **Build as the core differentiator** |
| **2. Course-synchronised ordering** (hold and fire courses; prep-time stagger so dishes finish together) | Mistimed courses, cold rotis | Medium (~2h for one person) | Rules | High (held → fired on screen) | Medium | **Recommended standout** |
| 3. Low-stock impact view ("Paneer low → 3 dishes affected, ~2 servings left") | The manager doesn't know what to restock first | Low | Rules | Medium | Low | Include it inside the alerts |
| 4. Flash drops (surplus bundles near closing) | Food waste | Low–medium | Rules | High | Weak fit for dine-in; food-safety and cannibalisation questions | Cut; mention as a roadmap item |
| 5. Walk-in waitlist with estimated wait | Queue at the door | Medium | Rules | Medium | Estimates without data are weak | Only if Tables means reservations |

**Not novel:** hold-and-fire coursing and timing based on prep times already exist in commercial POS and kitchen-display systems, and surplus-food apps already exist. Pitch it as "brought into a lightweight table-QR flow for Indian kitchens", not as an invention.

**Why this fits:** with 3 people you can afford one full standout. Course sync extends the *same* order flow rather than adding a separate module, it needs no internet or AI, and it covers Orders, Kitchen screen and Tables.

## D. Feature prioritisation
1. **Mandatory per the official page:** build an MVP, submit by 2:45, give a 3-minute demo. *Nothing else is verified.* Update this list after the briefing.
2. **Essential MVP (my recommendation):**
   - table-linked menu (`/t/4`) with dietary labels, spice level, price and **live availability**
   - cart and order placement (stock-checked, atomic)
   - staff order board with the state machine
   - a kitchen view (it can be the same board, filtered)
   - customer order-status page
   - ingredients with recipes, deduction, threshold alerts showing affected dishes and servings left, and restock
   - table status grid (available / occupied / needs cleaning)
   - the recommender (rules + local embeddings)
   - a reset script
3. **Standout:** course-synchronised ordering, with prep-time stagger hints.
4. **Nice to have:**
   - a simple table bill (it was in the earlier list)
   - a substitute suggestion when a dish sells out
   - a "for two people" combo within budget
   - an optional free LLM for wording
   - a manager toggle to force a dish unavailable
5. **Cut or postpone:**
   - interactive floor plan
   - reservations (**unless confirmed mandatory**; then build a minimal date/time/party-size form and list, ~1h, and drop the nice-to-haves)
   - payments and auth
   - forecasting
   - flash drops
   - voice input
   - images

## E. Workflows (data flow in brackets)

**Customer**
1. Scans the table QR code and lands on `/t/4` [GET /menu, which returns dishes with computed `servings_left` and availability].
2. Browses the menu, using filter chips.
3. Asks the recommender a question [POST /recommend, which returns 2–3 dish IDs with reasons; each has an Add button].
4. Puts items into the cart. Each item gets a course (auto: starters → 1, mains/breads → 2, desserts → 3), which the customer can change.
5. Places the order [POST /orders with an idempotency key]. If the order is rejected for stock, the customer sees which items are short, plus substitutes.
6. Sees the status page, which polls every 2s [GET /orders/:id]: per-course status, plus a **"Start next course"** button.

**Staff (manager and kitchen)**
1. The order board shows new orders, with sound and highlighting.
2. Staff press **Accept** or **Reject**. Rejecting releases the stock.
3. Course 1 shows as **Fired**; later courses show as **On hold** (greyed out but visible, so prep can start).
4. Staff mark dishes Preparing → Ready → Served.
5. When the customer or staff fires the next course, it moves to the Fired column with stagger hints, e.g. "Masala: start now · Roti: start in 8 min".
6. **Inventory panel:** quantities, thresholds and alert cards. Example alert: "**Paneer low**: 300 g left (~2 servings). Affects: Paneer Tikka, Paneer Butter Masala." Staff can restock from the panel.
7. **Tables grid:** tap to change a table's status. When an order is placed, its table becomes Occupied; marking it Served/paid lets staff set "Needs cleaning", then Available.

**Order lifecycle (state machine)**
- Orders move `placed → accepted → completed`, or `placed → rejected`, or `accepted → cancelled` (staff only).
- Each course moves `held → fired → preparing → ready → served`.
- Every transition is a guarded update, e.g. `UPDATE … SET status='accepted' WHERE id=? AND status='placed'`. If 0 rows change, the request was a duplicate or invalid and gets a 409 response.

**Inventory**
- **Deduct at placement, inside a single transaction.** The transaction:
  1. computes the required quantity per ingredient across all courses
  2. checks each ingredient's stock is at least that quantity
  3. deducts it
  4. writes the order
  5. writes `stock_movements(order_id, ingredient_id, qty, type='deduct')`
- **Why at placement:** it reserves stock for held courses and prevents two tables getting the last serving. It also makes menu availability correct instantly.
- **Reject or cancel** writes compensating `type='release'` rows and adds the stock back.
- **No double deduction:**
  - the `orders.idempotency_key` is UNIQUE, so a double click returns the same order
  - a UNIQUE index on `(order_id, ingredient_id, type)` stops the same movement being written twice
  - the client disables the button while the request is in flight
- **Insufficient stock:** reject the whole order with a per-item shortfall and suggestions. Don't do partial auto-fulfilment, which confuses both sides.

**Alerts**
- After every stock change, recompute for each ingredient: `low = qty <= threshold`.
- Affected dishes are recipes using that ingredient, and `servings_left(dish) = min(floor(qty / recipe_qty))`.
- Show a persistent **alert card** plus a toast once per crossing. Don't use modal popups, which block the demo.

**Recommendations: hybrid, offline-first (and a real use of ML)**
1. **Parse the hard constraints with rules:** veg/non-veg, "under ₹N", spicy/mild, "without X", "for two"; also handle common Hinglish words.
2. **Filter deterministically:** only available dishes that satisfy every hard constraint. *So it can't produce an invented or sold-out dish.*
3. **Rank semantically** using a **local sentence-embedding model** (e.g. `all-MiniLM-L6-v2` via `sentence-transformers`). It runs on CPU and offline, needs no GPU and no API, and is about 90 MB. Dish name, description and tags are embedded once at startup; the query is compared by cosine similarity. This handles "something like a burger" or "comfort food", which rules can't.
4. **Explain with a template:** "Vegetarian ✓ · spice 3/3 ✓ · ₹220 (under ₹250) ✓ · closest match to 'smoky, grilled'".
5. **No matches:** relax the softest constraint and say so, or ask one follow-up question.
6. **Allergy words:** "Our recipe doesn't list X, but please confirm with staff; cross-contact is possible." Never say "safe".
7. **Optional LLM** (a free tier such as Groq or Gemini; check today's limits): use it only to turn messy text into the constraint JSON. It has a 3s timeout and falls back to the rules, and its output is validated. It never chooses dishes.
- **Pre-download the model** if the rules allow it. If not, it downloads in about 1 minute with internet. The fallback is rules plus keyword overlap.
- **Why it isn't just a buzzword:** the embedding model handles vague taste language, the rules guarantee correctness, and stock keeps it honest.

**Standout: course sync**
- Each dish has a `prep_min`.
- When a course fires, the hint for each item is `start_offset = max(prep_min in course) − item.prep_min`.
- Label the hints as **estimates from configured prep times**.
- Log actual Preparing → Ready durations, so you can say "estimates calibrate from real data". You don't need to build the calibration.
- **Edge cases:**
  - firing early → warn "Course 1 still cooking"
  - a forgotten course → staff can fire it, and the board nudges after N minutes (it never auto-fires)
  - a long dish such as biryani → hint "start early"
  - a held course can be cancelled (stock is released); a fired course is locked
  - the table leaves → cancel held courses

## F. Technical architecture
| Part | Choice | Why / limits | Alternative |
|---|---|---|---|
| Backend | **Python FastAPI** | You know Python; auto-generated `/docs` for testing; free | Flask |
| DB | **SQLite** (`sqlite3` or SQLModel) | No setup, real transactions, a single file, offline | Postgres (not needed) |
| Frontend | **One static frontend served by FastAPI**: React + Vite if any member knows it; otherwise plain HTML + JS + Tailwind CDN | No build tooling needed in the plain option | — |
| Live updates | **Polling every 2s** (`/orders`, `/alerts`, `/tables`) | Simplest and most robust; fine for a demo | FastAPI WebSockets only if ahead |
| ML | `sentence-transformers` MiniLM on CPU | Free and offline; ~1s to load, ms per query | TF-IDF (scikit-learn) |
| LLM (optional) | A free hosted tier | Rate limits, needs internet | Rules (always on) |
| Network | Laptop runs `uvicorn --host 0.0.0.0`; phones join **your own phone hotspot**; the QR code points to `http://<laptop-ip>:8000/t/4` | Works without internet and avoids venue Wi-Fi isolation | All views in tabs on one laptop |
| Deploy | Local laptop (primary). Render free tier or a Cloudflare tunnel only if a public URL is required | Free tiers have a cold start | — |

**Not Streamlit for this:** its rerun model makes two-sided live updates and per-device sessions awkward. Use it only as a last-resort staff dashboard.

**Data model (MVP)**
- `menu_items`: id, name, description, category, price, is_veg, spice (0–3), tags, allergens, prep_min, course_default, manual_off
- `ingredients`: id, name, unit, qty, threshold
- `recipes`: menu_item_id, ingredient_id, qty_per_serving (many-to-many)
- `tables`: id, label, status (available / occupied / cleaning)
- `orders`: id, table_id, status, idempotency_key UNIQUE, created_at
- `order_items`: id, order_id, menu_item_id, qty, unit_price, course_no
- `order_courses`: order_id, course_no, status, fired_at, ready_at
- `stock_movements`: order_id, ingredient_id, qty, type (deduct/release/restock); UNIQUE on `(order_id, ingredient_id, type)` for order movements
- Alerts are **computed, not stored**. The customer is identified by the order ID kept in localStorage, with no accounts. Add `reservations` (name, party size, datetime, table_id) only if confirmed required.

## G. Implementation plan (verified window: 9:00–2:45, lunch 12:00–12:30, about 5h15m)
| Time | Phase | Exit criterion |
|---|---|---|
| 8:50 | Briefing: ask the questions in A | Scope adjusted |
| 9:00–9:30 | **Phase 0, all three:** repo, schema, API contract (endpoints and JSON shapes), seed data, run hello world on all 3 laptops and a phone over the hotspot | Every endpoint is stubbed with fake JSON, so nobody is blocked |
| 9:30–10:50 | **Phase 1, in parallel:** core build (see H) | Each slice works against the stubs |
| 10:50–11:15 | **Integration 1** | Phone order → board → accept → stock drop → alert → status update on phone |
| 11:15–11:30 | Reset and rehearse 60s | **Checkpoint for the 11:30 judges:** the connected loop with the rules-only recommender |
| 11:30–12:00 | Note judge feedback; fix bugs | |
| 12:00–12:30 | Lunch + **code walkthrough swap** (10 min per person) | |
| 12:30–1:45 | **Phase 2:** course sync, embedding ranker, affected-dishes alerts, tables lifecycle; nice-to-haves only if done | |
| 1:45 | **Feature freeze** + Integration 2 | Full demo story runs twice |
| 2:00 | **Checkpoint for the 2:00 judges:** full story | |
| 2:15–2:35 | Bug fixes only; README; `DECISIONS.md`; 90s backup video | |
| 2:35–2:45 | Two timed rehearsals, reset, submit | |

**Dependency order:** schema → order transaction → state machine → everything else. Course sync depends on `course_no` being in the schema **from 9:00**.

**Escalation rule:** anything 20 minutes over its estimate gets its simpler version or gets cut (see J).

## H. Three-person split (vertical, so each person owns a story they can explain)
- **P1: Guest and AI (you, the AI/ML member)**
  - customer menu, filters, cart and status page (with the Start next course button)
  - the recommender: parser, filter, embeddings, templates, optional LLM, recommendation tests
- **P2: Core engine and backend**
  - schema, seed and `/reset`
  - order transaction, idempotency and state machine
  - stock movements, availability and alerts computation
  - course fire endpoint and stagger calculation
  - tables API
- **P3: Staff experience and demo owner**
  - order and kitchen board with held/fired columns
  - inventory panel and alert cards
  - tables grid
  - optional bill
  - owns the demo script, README and backup video
- **Unblocking:**
  - P2 publishes stubbed endpoints by 9:30, so P1 and P3 build against fake JSON first
  - one shared repo; commit small changes; pull every 30 minutes
  - nobody edits another person's files without telling them
- **Integration:** 10:50, 1:45 and 2:30, all three together.
- **Everyone understands everything:**
  - the lunch walkthrough swap
  - each person can explain (a) the order transaction, (b) the recommender pipeline and (c) the course state machine
  - `DECISIONS.md` lists each choice → why → alternative rejected. That's your prep for the "Why did you build it this way?" interviews.

## I. Demo and pitch (3 minutes; P1 drives the phone, P3 drives the staff laptop on the projector, P2 narrates)
**Pitch (20s, P2):** "In busy restaurants the menu doesn't know what the kitchen has, and the kitchen doesn't know when the table is ready for the next course. We connected the customer's phone, the kitchen and the stock room into one live system. Customers are only offered what can be cooked, and dishes arrive when the table wants them."

| Time | Action | Who |
|---|---|---|
| 0:20–0:55 | Phone, table 4: "spicy veg under ₹250". Two matches appear with reasons. Add Paneer Tikka (course 1), then Paneer Butter Masala + 4 rotis (course 2). Place the order | P1 |
| 0:55–1:20 | The order appears on the board → Accept. Course 1 is Fired; course 2 is greyed out On hold. The phone status updates | P3 |
| 1:20–1:45 | Alert card: "Paneer low: 300 g, ~2 servings. Affects 2 dishes." Paneer Tikka now shows "2 left" on the phone | P3 → P1 |
| 1:45–2:15 | **Standout:** starter marked Served → P1 taps "Start next course" → course 2 fires with "Masala: start now · Roti: start in 8 min" | P1 + P3 |
| 2:15–2:35 | Ready → served → table set to "needs cleaning" → available; show the bill if it's built | P3 |
| 2:35–3:00 | "The rules guarantee correctness; the ML model understands taste. It runs fully offline. Next: learning prep times from real data, and surplus-food drops." | P2 |

**Seed data:** paneer starts at 450 g, Paneer Tikka uses 150 g and the threshold is 350 g, so one order triggers the alert. Rehearse with `/reset` before every run.

## J. Risks and fallback scope
- **Technical risks:**
  - integration late in the day (mitigated by the 9:30 stubs and 10:50 integration)
  - the venue network (use the hotspot)
  - the embedding model failing to download (fallback: rules + TF-IDF)
  - a messy demo state (`/reset`)
  - a single laptop failing (the repo runs on all 3 laptops)
- **Product risks:**
  - judges see it as "another ordering app", so lead with the two live moments
  - Tables turns out to mean reservations, so build the minimal form and drop the nice-to-haves
- **Time sinks:** UI polish, the floor plan, auth, WebSockets, LLM prompt tweaking, CSS for the bill.
- **Cut in this order:**
  1. the bill and the combo recommendation
  2. the optional LLM
  3. stagger hints (keep hold/fire)
  4. embeddings (rules only)
  5. course sync entirely (the demo becomes the stock-aware story)
- **Protected core (never cut):** menu → order → board → stock → alert → status.
- **Live-demo fallbacks:**
  - all views in a 2×2 tab layout on one laptop
  - the 90s backup video
  - screenshots in the README

## Verification (on the day)
- **Core flow:** order → deduction is exact, the alert fires at the threshold, status updates reach the phone within 2s.
- **Double submit:** click Place Order twice → one order and one deduction.
- **Limited stock:** two tabs order the last serving → one succeeds, the other gets a clear shortfall message.
- **Reject or cancel:** stock is restored, with release rows written.
- **Recommendations:** a list of 15 test queries. Check that every result satisfies the hard constraints, that no unavailable or invented dish appears, and that the AI-off mode still answers.
- **Tables:** the status lifecycle works; held courses are cancelled when the table is cleared.
- **Network:** run the whole demo with Wi-Fi off, using the hotspot only.
- Do a timed rehearsal before 11:30, 2:00 and 2:45.

## After approval
I'll save four files in the session folder for you to send:
- `hackathon-plan.md`: this plan
- `CONTRACT.md`: the shared contract (Appendix 1)
- `prompt-P2-backend.md` (Appendix 2)
- `prompt-P3-staff.md` (Appendix 3)

Commit `CONTRACT.md` to the repo root at 9:00, before anyone starts. I won't write any app code. Confirm at the briefing that AI coding assistants (Codex, Claude) are allowed.

---

## Appendix 1: CONTRACT.md (all three must follow it; change it only by agreement)

````markdown
# Restaurant MVP — Shared Contract (v1)

## Stack
- Backend: Python 3.11+, FastAPI, Uvicorn, SQLite via the standard `sqlite3` module. Single DB file `backend/restaurant.db`.
- Frontend: plain HTML + vanilla JS + Tailwind via CDN. No build step. Served by FastAPI as static files.
- Live updates: every screen polls the API every 2 seconds. No WebSockets in v1.
- Run: `uvicorn backend.app:app --host 0.0.0.0 --port 8000 --reload`
- Everything must work with NO internet (phones join a laptop hotspot).

## Repo layout and ownership
backend/app.py            P2 (FastAPI app, routes, static mounts)
backend/db.py             P2 (schema, connection, seed loader)
backend/engine.py         P2 (orders, stock, courses, alerts logic)
backend/seed.json         P2 (demo data)
backend/recommend.py      P1 (exposes `recommend(query: str, menu: list[dict]) -> dict`)
frontend/customer/        P1 (served at /t/{table_id})
frontend/staff/           P3 (served at /staff)
frontend/shared/api.js    P3 creates; everyone may add functions (tell the team)
tests/                    whoever owns the code under test
Never edit another person's files without telling them.

## Order and course lifecycle
Order status: placed -> accepted -> completed | placed -> rejected | accepted -> cancelled
Course status: held -> fired -> preparing -> ready -> served
- On placement, all courses are `held` and stock for ALL courses is deducted in one transaction.
- On accept, the lowest course_no becomes `fired`.
- Further courses are fired by the customer or staff via the fire endpoint.
- Reject/cancel releases stock for every course not yet `preparing`. (v1 simplification: release all.)
- When every course is `served`, the order becomes `completed`.
- Every transition is a guarded update; an invalid or duplicate transition returns 409
  {"error":"invalid_transition","from":"...","to":"..."}.

## Data shapes
MenuItem: {id, name, description, category, price, is_veg, spice (0-3), tags: [str],
           allergens: [str], prep_min, course_default, available: bool, servings_left: int}
Order: {id, table_id, status, created_at, total,
        items: [{menu_item_id, name, qty, unit_price, course_no}],
        courses: [{course_no, status, fired_at, ready_at,
                   hints: [{menu_item_id, name, start_in_min}]}]}
Ingredient: {id, name, unit, qty, threshold, low: bool,
             affected_dishes: [{id, name, servings_left}]}
Alert: {ingredient_id, name, qty, unit, min_servings_left, affected_dishes: [...], message}
Table: {id, label, status: "available"|"occupied"|"cleaning", active_order_id|null}

## Endpoints (all JSON, prefix /api)
GET  /api/menu                                  -> [MenuItem]
POST /api/recommend {query}                     -> {recommendations:[{menu_item_id, reason}], note, mode}
POST /api/orders {table_id, idempotency_key, items:[{menu_item_id, qty, course_no}]}
     -> 201 Order | 200 Order (same idempotency_key seen before)
     | 409 {"error":"insufficient_stock","shortfalls":[{menu_item_id,name,requested,max_available}]}
GET  /api/orders/{id}                           -> Order
GET  /api/orders?active=true                    -> [Order]  (placed or accepted, newest first)
POST /api/orders/{id}/accept | /reject | /cancel -> Order
POST /api/orders/{id}/courses/{n}/fire          -> Order (hints computed at fire time)
POST /api/orders/{id}/courses/{n}/status {status: "preparing"|"ready"|"served"} -> Order
GET  /api/inventory                             -> [Ingredient]
POST /api/inventory/{id}/restock {qty}          -> Ingredient   (adds qty)
GET  /api/alerts                                -> [Alert]  (ingredients with qty <= threshold)
GET  /api/tables                                -> [Table]
POST /api/tables/{id}/status {status}           -> Table
POST /api/menu/{id}/toggle {manual_off: bool}   -> MenuItem
POST /api/reset                                 -> {"ok": true}  (wipe DB, reload seed.json)

## Rules
- servings_left(dish) = min over recipe of floor(ingredient.qty / qty_per_serving); available = servings_left > 0 and not manual_off.
- Stagger hint: start_in_min = max(prep_min in course) - item.prep_min. Label as an estimate in the UI.
- Placing an order sets its table to "occupied".
- Prices in INR, integers.

## Demo seed (must exist)
Tables 1-6. Paneer 450 g, threshold 350 g. Paneer Tikka (starter, veg, spice 3, ₹240, uses 150 g paneer, prep 12).
Paneer Butter Masala (main, veg, spice 2, ₹260, 100 g paneer, prep 15). Butter Roti (bread, veg, ₹40, prep 4).
Plus about 8 more dishes (veg and non-veg, spice 0-3, ₹80-₹350) so recommendations have real choices.
````

## Appendix 2: Prompt for P2 (Codex): Core engine and backend

````text
You are helping me build the backend of a restaurant MVP at a hackathon. The build window is today, 9:00–2:45, with judge checkpoints at 11:30 and 2:00. I am P2. I own backend/app.py, backend/db.py, backend/engine.py and backend/seed.json. Read CONTRACT.md in the repo root first and follow it exactly: endpoints, JSON shapes, lifecycle and rules. Do not edit frontend/ or backend/recommend.py (P1 owns it).

Stack: Python 3.11+, FastAPI, Uvicorn, sqlite3 (standard library). No ORM, no external services, must run offline.

Work in this order and stop after each step so I can test:

1. STUBS FIRST (needed within 25 minutes; teammates build against them):
   - Create a FastAPI app with every endpoint in CONTRACT.md returning realistic hard-coded JSON in the exact shapes.
   - Mount frontend/customer at /t/{table_id} (serve its index.html for any table id) and frontend/staff at /staff.
   - Add CORS allow-all.
   - Add a requirements.txt.
   - Tell me the run command.

2. SCHEMA + SEED:
   - Tables: menu_items, ingredients, recipes(menu_item_id, ingredient_id, qty_per_serving), tables, orders (idempotency_key UNIQUE), order_items, order_courses, stock_movements(order_id, ingredient_id, qty, type IN ('deduct','release','restock')).
   - Add a UNIQUE index on (order_id, ingredient_id, type) where order_id is not null.
   - Write seed.json with the demo data in CONTRACT.md (about 11 dishes, realistic Indian menu, recipes for every dish).
   - POST /api/reset drops and reloads everything.

3. ORDER PLACEMENT in engine.py, in ONE transaction (BEGIN IMMEDIATE):
   - If the idempotency_key already exists, return that order with 200.
   - Sum the required ingredients across all items × qty.
   - Check stock. On shortfall, roll back and return 409 insufficient_stock with per-dish max_available.
   - Deduct the stock, insert the order, items and courses (all 'held'), and stock_movements rows.
   - Set the table to occupied.

4. STATE MACHINE: guarded UPDATE ... WHERE status=? for accept / reject / cancel / fire / course status, returning 409 invalid_transition when 0 rows change.
   - Accept fires the lowest course.
   - Reject/cancel writes 'release' movements and restores stock exactly once.
   - Fire computes stagger hints.
   - When all courses are served, the order is completed.

5. READ MODELS: menu with computed servings_left/available, inventory with low + affected_dishes, alerts with a human message like "Paneer is low: 300 g left (~2 servings). Affects: Paneer Tikka, Paneer Butter Masala.", restock, tables, menu toggle.

6. /api/recommend: call recommend(query, menu) from backend/recommend.py. If that import fails, return a stub so the endpoint never breaks.

7. TESTS (pytest + FastAPI TestClient) in tests/test_engine.py:
   - a placed order deducts exactly once
   - the same idempotency_key twice gives one order
   - two orders competing for the last serving → the second gets 409
   - reject restores stock
   - invalid transitions give 409
   - an alert appears at the threshold
   - stagger hints are correct

Keep code simple and commented so I can explain every line in a solo interview. Also add a short section to DECISIONS.md: why deduct at placement, why SQLite, why polling, how double deduction is prevented.
````

## Appendix 3: Prompt for P3 (Codex): Staff experience

````text
You are helping me build the staff-side web UI of a restaurant MVP at a hackathon. The build window is today, 9:00–2:45, with judge checkpoints at 11:30 and 2:00. I am P3. I own frontend/staff/ and I create frontend/shared/api.js. Read CONTRACT.md in the repo root first and follow it exactly. Do not edit backend/ or frontend/customer/.

Stack: plain HTML + vanilla JS + Tailwind via CDN. No build step, no frameworks. It must work offline, so avoid any other CDN dependency beyond Tailwind; if Tailwind can't load, the page must still be usable. The page is served by the backend at /staff and talks to /api/* on the same origin.

Work in this order and stop after each step so I can test:

1. frontend/shared/api.js: small fetch wrappers for every endpoint in CONTRACT.md. Each returns parsed JSON, throws on non-2xx with the error body, and includes a poll(fn, ms=2000) helper.
   - Add a MOCK flag (true by default until the backend is ready) that returns realistic fake data, so I can build before the backend exists.

2. frontend/staff/index.html: a single page sized for a laptop on a projector (large, legible type, high contrast), with a header containing "Reset demo" (calls /api/reset, with a confirm) and four panels:
   a. ORDER BOARD (the main area): columns New (placed) / Cooking (courses fired or preparing) / On hold (held courses, greyed out but readable) / Ready.
      - Each card shows table, order #, time since placed, and items with qty grouped by course.
      - Buttons for the valid next action only: Accept / Reject on new orders; Preparing → Ready → Served per course; "Fire course N" on held courses.
      - When a course is fired, show its hints, e.g. "Paneer Butter Masala: start now · Butter Roti: start in 11 min (estimate)".
      - Play a short beep and highlight when a new order arrives.
      - Disable buttons while a request is in flight. Show a 409 response as a small inline message, not an alert().
   b. ALERTS: persistent cards from /api/alerts (ingredient, qty, ~servings left, affected dishes). Show a toast only the first time an ingredient becomes low. No modal popups.
   c. INVENTORY: a table of ingredients (qty, unit, threshold) with low rows highlighted, and a Restock input + button per row.
   d. TABLES: a grid of table tiles coloured by status (available / occupied / cleaning). Clicking cycles occupied → cleaning → available. Show the active order # on occupied tables.

3. Poll orders, alerts, inventory and tables every 2s. Avoid flicker: re-render only changed panels, and keep scroll position.

4. OPTIONAL, only after everything above works: a "Bill" button on completed orders showing itemised lines, subtotal, GST 5% (configurable constant) and total, printable with window.print().

5. Make a tests/manual-staff-checklist.md that lists the clicks to verify each feature.

I also own the demo: draft a README.md section "How to run the demo" (start the server, connect phones to the hotspot, open /t/4 on the phone and /staff on the laptop, run Reset first). Keep code simple and commented so I can explain every line in a solo interview.
````

*(P1, the guest + AI slice, is yours. If you want, I can write the same kind of prompt for your own slice: the customer pages and `recommend.py`.)*
