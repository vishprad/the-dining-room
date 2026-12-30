# Restaurant MVP — Shared Contract (v2)

## What changed in v2 (read this first)
1. **GST billing.** Every Order now carries `subtotal`, `cgst_paise`, `sgst_paise`, `round_off_paise`
   and `total`. **`total` is now the amount payable (incl. GST, rounded)**, no longer the plain sum.
   New endpoints: `GET /api/tables/{id}/bill` and `POST /api/tables/{id}/pay`. See "Money and GST".
2. **MenuItem gets `ingredients: [str]`** (ingredient names from the recipes table), so the
   recommender can handle "without mushrooms".
3. **`/api/recommend` response gets `understood`** (what the recommender parsed, shown on the phone).
4. **Order gets `paid_at`** (null until the table's bill is paid).
5. Frontend: Tailwind via CDN is optional. The customer page uses plain CSS so it looks right offline.

## Stack
- Backend: Python 3.11+, FastAPI, Uvicorn, SQLite via the standard `sqlite3` module. Single DB file `backend/restaurant.db`.
- Frontend: plain HTML + vanilla JS, no build step. Served by FastAPI as static files.
  Tailwind via CDN is allowed but the page must stay usable if it fails to load (no internet).
- Live updates: every screen polls the API every 2 seconds. No WebSockets.
- Run: `uvicorn backend.app:app --host 0.0.0.0 --port 8000 --reload`
- Everything must work with NO internet (phones join a laptop hotspot).

## Repo layout and ownership
backend/app.py            P2 (FastAPI app, routes, static mounts)
backend/db.py             P2 (schema, connection, seed loader)
backend/engine.py         P2 (orders, stock, courses, alerts, billing logic)
backend/seed.json         P2 (demo data)
backend/recommend.py      P1 (exposes `recommend(query: str, menu: list[dict]) -> dict`)
frontend/customer/        P1 (single file index.html, served at /t/{table_id})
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
           allergens: [str], ingredients: [str], prep_min, course_default,
           available: bool, servings_left: int}
Order: {id, table_id, status, created_at, paid_at|null,
        subtotal, cgst_paise, sgst_paise, round_off_paise, total,
        items: [{menu_item_id, name, qty, unit_price, course_no}],
        courses: [{course_no, status, fired_at, ready_at,
                   hints: [{menu_item_id, name, start_in_min}]}]}
Bill: {table_id, order_ids: [int], gst_rate_percent: 5,
       lines: [{menu_item_id, name, qty, unit_price, amount}],   (same dish merged across orders)
       subtotal, cgst_paise, sgst_paise, round_off_paise, total, paid: bool}
Ingredient: {id, name, unit, qty, threshold, low: bool,
             affected_dishes: [{id, name, servings_left}]}
Alert: {ingredient_id, name, qty, unit, min_servings_left, affected_dishes: [...], message}
Table: {id, label, status: "available"|"occupied"|"cleaning", active_order_id|null}

## Endpoints (all JSON, prefix /api)
GET  /api/menu                                  -> [MenuItem]
POST /api/recommend {query}                     -> {recommendations:[{menu_item_id, reason}], note, mode, understood}
POST /api/orders {table_id, idempotency_key, items:[{menu_item_id, qty, course_no}]}
     -> 201 Order | 200 Order (same idempotency_key seen before)
     | 409 {"error":"insufficient_stock","shortfalls":[{menu_item_id,name,requested,max_available}]}
GET  /api/orders/{id}                           -> Order
GET  /api/orders?active=true                    -> [Order]  (placed or accepted, newest first)
POST /api/orders/{id}/accept | /reject | /cancel -> Order
POST /api/orders/{id}/courses/{n}/fire          -> Order (hints computed at fire time)
POST /api/orders/{id}/courses/{n}/status {status: "preparing"|"ready"|"served"} -> Order
GET  /api/tables/{id}/bill                      -> Bill  (NEW: all unpaid placed/accepted/completed orders of the table)
POST /api/tables/{id}/pay                       -> Bill with paid: true  (NEW: sets paid_at on those orders,
                                                   table -> "cleaning"; 409 {"error":"nothing_to_pay"} if none)
GET  /api/inventory                             -> [Ingredient]
POST /api/inventory/{id}/restock {qty}          -> Ingredient   (adds qty)
GET  /api/alerts                                -> [Alert]  (ingredients with qty <= threshold)
GET  /api/tables                                -> [Table]
POST /api/tables/{id}/status {status}           -> Table
POST /api/menu/{id}/toggle {manual_off: bool}   -> MenuItem
POST /api/reset                                 -> {"ok": true}  (wipe DB, reload seed.json)

## Money and GST (NEW)
- Menu prices are whole rupees and EXCLUDE GST (shown as "Prices exclude 5% GST").
- GST for a standalone restaurant: 5% total, shown as CGST 2.5% + SGST 2.5%. One constant: GST_RATE_BP = 500.
  (Team: double-check the rate before the demo; keep it configurable.)
- No service charge.
- Tax is calculated on the whole subtotal (per order, and again for the table's bill), never per dish.
- Fields: `subtotal` and `total` are whole rupees. `cgst_paise`, `sgst_paise`, `round_off_paise` are integer paise
  (₹10.75 = 1075). Never use floats for money.
- Exact formula (Python and JS must give identical results; round half up):
    subtotal_paise  = subtotal * 100
    cgst_paise      = (subtotal_paise * 250 + 5000) // 10000      # 2.5%
    sgst_paise      = cgst_paise
    raw             = subtotal_paise + cgst_paise + sgst_paise
    total           = (raw + 50) // 100                          # nearest rupee, half up
    round_off_paise = total * 100 - raw                          # between -49 and +50
- Test vectors (subtotal -> cgst_paise, sgst_paise, round_off_paise, total):
    430 -> 1075, 1075, +50, 452
    660 -> 1650, 1650,   0, 693
    190 ->  475,  475, +50, 200
    241 ->  603,  603,  -6, 253
      0 ->    0,    0,   0,   0
- The bill shows "GSTIN: demo" — never a real GSTIN.

## Rules
- servings_left(dish) = min over recipe of floor(ingredient.qty / qty_per_serving); available = servings_left > 0 and not manual_off.
- Stagger hint: start_in_min = max(prep_min in course) - item.prep_min. Label as an estimate in the UI.
- Placing an order sets its table to "occupied". Paying the bill sets it to "cleaning".

## Demo seed (must exist)
Tables 1-6. Paneer 450 g, threshold 350 g. Paneer Tikka (starter, veg, spice 3, ₹240, uses 150 g paneer, prep 12).
Paneer Butter Masala (main, veg, spice 2, ₹260, 100 g paneer, prep 15). Butter Roti (bread, veg, ₹40, prep 4).
Plus about 8 more dishes (veg and non-veg, spice 0-3, ₹80-₹350) so recommendations have real choices.
