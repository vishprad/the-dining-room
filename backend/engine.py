"""Recipe-aware inventory and transactional order lifecycle."""
import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from math import floor

from . import db

GST_RATE_BP = 500  # Demo contract, configurable in one place.
HOLD_SECONDS = 180      # a cart hold lasts 3 minutes unless the customer renews it
MAX_HELD_PER_DISH = 6   # one cart can't hold more than this of a dish (stops blocking the menu)

def gst_breakup(subtotal):
    tax = (subtotal * 100 * (GST_RATE_BP // 2) + 5000) // 10000
    raw = subtotal * 100 + 2 * tax
    total = (raw + 50) // 100
    return {"subtotal": subtotal, "cgst_paise": tax, "sgst_paise": tax,
            "round_off_paise": total * 100 - raw, "total": total}

class DomainError(Exception):
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload

def missing(message="Not found"):
    raise DomainError(404, {"detail":message})

def invalid(old, new):
    raise DomainError(409, {"error":"invalid_transition","from":old,"to":new})

def now():
    return datetime.now(timezone.utc).isoformat()

def held_ingredients(conn, exclude_holder=None):
    """Ingredient amounts held in active carts, except `exclude_holder`'s own cart.
    Holds are per dish, but two dishes can share an ingredient (paneer), so we
    always reason in ingredients: 2 Paneer Tikka in a cart holds 300 g of paneer."""
    rows = conn.execute("""
      SELECT r.ingredient_id AS id, SUM(h.qty * r.qty) AS held FROM cart_holds h
      JOIN recipes r ON r.menu_id = h.menu_item_id
      WHERE h.expires_at > ? AND h.holder IS NOT ?
      GROUP BY r.ingredient_id
    """, (time.time(), exclude_holder)).fetchall()
    return {r["id"]: r["held"] for r in rows}

def menu(conn, holder=None, count_holds=False):
    """Menu with live servings_left. With count_holds, stock held in OTHER carts is
    not available to this viewer; `reserved_elsewhere` says how many servings that is."""
    held = held_ingredients(conn, holder) if count_holds else {}
    result = []
    for row in conn.execute("SELECT * FROM menu ORDER BY id"):
        item = json.loads(row["data"])
        requirements = conn.execute("""
          SELECT i.id, i.name, i.qty AS remaining, r.qty AS needed FROM recipes r
          JOIN ingredients i ON i.id=r.ingredient_id WHERE r.menu_id=?
        """, (row["id"],)).fetchall()
        physical = min((floor(r["remaining"]/r["needed"]) for r in requirements), default=0)
        left = min((floor(max(0, r["remaining"] - held.get(r["id"], 0))/r["needed"]) for r in requirements), default=0)
        if count_holds: item["reserved_elsewhere"] = physical - left
        names = [r["name"].lower() for r in requirements]
        allergens = set(item.get("allergens", []))
        if allergens.intersection({"milk", "dairy"}) or set(names).intersection({"milk", "paneer", "butter"}):
            allergens.add("dairy")
        if allergens.intersection({"wheat", "gluten"}) or "wheat flour" in names:
            allergens.add("gluten")
        result.append({**item,"ingredients":names,"allergens":sorted(allergens),
                       "servings_left":left,"available":left>0 and not row["manual_off"]})
    return result

def lookup(rows, id):
    for row in rows:
        if row["id"] == id:
            return row
    missing()

def inventory(conn):
    items = {i["id"]:i for i in menu(conn)}
    result = []
    for row in conn.execute("SELECT * FROM ingredients ORDER BY id"):
        dishes = conn.execute("SELECT menu_id FROM recipes WHERE ingredient_id=? ORDER BY menu_id", (row["id"],))
        affected = [{k:items[r["menu_id"]][k] for k in ("id","name","servings_left")} for r in dishes]
        result.append({**dict(row),"low":row["qty"]<=row["threshold"],"affected_dishes":affected})
    return result

def alerts(conn):
    return [{ "ingredient_id":i["id"], "name":i["name"],"qty":i["qty"],"unit":i["unit"],
        "min_servings_left":min((d["servings_left"] for d in i["affected_dishes"]),default=0),
        "affected_dishes":i["affected_dishes"],"message":f"{i['name']} is low: {i['qty']:g} {i['unit']} left."}
        for i in inventory(conn) if i["low"]]

def restock(conn, id, qty):
    if not conn.execute("UPDATE ingredients SET qty=qty+? WHERE id=?", (qty,id)).rowcount:
        missing()
    return lookup(inventory(conn),id)

def toggle(conn, id, off):
    if not conn.execute("UPDATE menu SET manual_off=? WHERE id=?", (int(off),id)).rowcount:
        missing()
    return lookup(menu(conn),id)

def get_order(conn, id):
    row=conn.execute("SELECT data FROM orders WHERE id=?", (id,)).fetchone()
    if not row: missing("Order not found")
    return json.loads(row["data"])

def list_orders(conn, active=False):
    sql="SELECT data FROM orders"
    if active: sql+=" WHERE status IN ('placed','accepted')"
    return [json.loads(r["data"]) for r in conn.execute(sql+" ORDER BY id DESC")]

def save_order(conn, order):
    conn.execute("UPDATE orders SET status=?,data=? WHERE id=?",
                 (order["status"],json.dumps(order),order["id"]))
    return order

def place(conn, request, customer_session=None, holder=None):
    previous=conn.execute("SELECT data,customer_session FROM orders WHERE idempotency_key=?", (request.idempotency_key,)).fetchone()
    if previous:
        existing=json.loads(previous['data'])
        def fingerprint(items):
            totals=defaultdict(int)
            for item in items: totals[(item['menu_item_id'],item['course_no'])]+=item['qty']
            return dict(totals)
        if previous['customer_session'] != customer_session or existing['table_id'] != request.table_id or fingerprint(existing['items']) != fingerprint([i.model_dump() for i in request.items]):
            raise DomainError(409,{'error':'idempotency_conflict'})
        return existing,False
    if not conn.execute("SELECT 1 FROM tables WHERE id=?", (request.table_id,)).fetchone():
        missing("Table not found")
    dishes={d["id"]:d for d in menu(conn)}
    # Stock held in other customers' carts is not ours to order; our own hold is.
    others=held_ingredients(conn, holder)
    remaining={r["id"]:r["qty"]-others.get(r["id"],0) for r in conn.execute("SELECT id,qty FROM ingredients")}
    recipes=defaultdict(dict)
    for r in conn.execute("SELECT * FROM recipes"):
        recipes[r["menu_id"]][r["ingredient_id"]]=r["qty"]
    quantities=defaultdict(int)
    for entry in request.items:
        if entry.menu_item_id not in dishes: missing("Menu item not found")
        quantities[entry.menu_item_id]+=entry.qty
    # Validate aggregate quantities and competing dishes against the same ingredient budget.
    shortfalls=[]
    for id,qty in quantities.items():
        dish=dishes[id]
        recipe=recipes[id]
        maximum=min((floor(remaining[i]/q) for i,q in recipe.items()),default=0) if dish["available"] else 0
        if qty>maximum:
            shortfalls.append({"menu_item_id":id,"name":dish["name"],"requested":qty,"max_available":maximum})
        else:
            for i,q in recipe.items(): remaining[i]-=q*qty
    if shortfalls: raise DomainError(409,{"error":"insufficient_stock","shortfalls":shortfalls})
    items=[]
    reservations=defaultdict(float)
    for entry in request.items:
        d=dishes[entry.menu_item_id]
        items.append({"menu_item_id":d["id"],"name":d["name"],"qty":entry.qty,"unit_price":d["price"],"course_no":entry.course_no})
        for i,q in recipes[d["id"]].items(): reservations[(entry.course_no,i)]+=q*entry.qty
    stamp=now()
    cursor=conn.execute("INSERT INTO orders(table_id,idempotency_key,status,created_at,data,customer_session) VALUES (?,?,?,?,?,?)",
                          (request.table_id,request.idempotency_key,"placed",stamp,"{}",customer_session))
    order={"id":cursor.lastrowid,"table_id":request.table_id,"status":"placed","created_at":stamp,
           **gst_breakup(sum(i["qty"]*i["unit_price"] for i in items)),"paid_at":None,"items":items,
           "courses":[{"course_no":n,"status":"held","fired_at":None,"ready_at":None,"hints":[]} for n in sorted({i["course_no"] for i in items})]}
    for (course,i),qty in reservations.items():
        conn.execute("UPDATE ingredients SET qty=qty-? WHERE id=?", (qty,i))
        conn.execute("INSERT INTO reservations VALUES (?,?,?,?)", (order["id"],course,i,qty))
    conn.execute("UPDATE tables SET status='occupied' WHERE id=?", (request.table_id,))
    if holder: conn.execute("DELETE FROM cart_holds WHERE holder=?", (holder,))  # the hold became a real order
    return save_order(conn,order),True

def set_holds(conn, holder, table_id, items):
    """Replace this cart's holds with `items` ([(menu_item_id, qty)]) in one locked step.
    Each dish gets as much as is free (stock minus other carts' holds, capped per dish);
    anything that didn't fit comes back in `shortfalls`. Calling it again renews the timer;
    an empty list releases everything."""
    if not conn.execute("SELECT 1 FROM tables WHERE id=?", (table_id,)).fetchone():
        missing("Table not found")
    conn.execute("DELETE FROM cart_holds WHERE expires_at <= ?", (time.time(),))
    dishes = {d["id"]: d for d in menu(conn)}
    others = held_ingredients(conn, holder)
    remaining = {r["id"]: r["qty"] - others.get(r["id"], 0) for r in conn.execute("SELECT id,qty FROM ingredients")}
    recipes = defaultdict(dict)
    for r in conn.execute("SELECT * FROM recipes"):
        recipes[r["menu_id"]][r["ingredient_id"]] = r["qty"]
    wanted = defaultdict(int)
    for menu_item_id, qty in items:
        if menu_item_id not in dishes: missing("Menu item not found")
        wanted[menu_item_id] += qty
    held, shortfalls = [], []
    for id, qty in wanted.items():
        if qty <= 0: continue
        recipe = recipes[id]
        free = min((floor(max(0, remaining[i])/q) for i, q in recipe.items()), default=0) if dishes[id]["available"] else 0
        got = min(qty, free, MAX_HELD_PER_DISH)
        if got < qty:
            shortfalls.append({"menu_item_id": id, "name": dishes[id]["name"], "requested": qty, "max_available": got,
                               "reason": "limit" if got == MAX_HELD_PER_DISH and free > got else "stock"})
        if got > 0:
            for i, q in recipe.items(): remaining[i] -= q * got
            held.append({"menu_item_id": id, "qty": got})
    expires = time.time() + HOLD_SECONDS
    conn.execute("DELETE FROM cart_holds WHERE holder=?", (holder,))
    conn.executemany("INSERT INTO cart_holds VALUES (?,?,?,?,?)",
                     [(holder, table_id, h["menu_item_id"], h["qty"], expires) for h in held])
    return {"items": held, "shortfalls": shortfalls, "expires_in": HOLD_SECONDS if held else 0}

def course_for(order, n):
    for c in order["courses"]:
        if c["course_no"]==n: return c
    missing("Course not found")

def fire(conn, order, course):
    if order["status"]!="accepted" or course["status"]!="held":
        invalid(course["status"],"fired")
    ids={i["menu_item_id"] for i in order["items"] if i["course_no"]==course["course_no"]}
    dishes=[d for d in menu(conn) if d["id"] in ids]
    longest=max(d["prep_min"] for d in dishes)
    course.update(status="fired",fired_at=now(),hints=[{"menu_item_id":d["id"],"name":d["name"],"start_in_min":longest-d["prep_min"]} for d in dishes])
    from . import kitchen
    kitchen.ensure_tasks(conn, order, course)
    return save_order(conn,order)

def action(conn,id,target):
    order=get_order(conn,id)
    required={"accepted":"placed","rejected":"placed","cancelled":"accepted"}[target]
    if order["status"]!=required: invalid(order["status"],target)
    if target in ("rejected", "cancelled") and order.get("paid_at"):
        raise DomainError(409, {"error":"paid_order", "detail":"Paid orders require manual settlement"})
    order["status"]=target
    if target=="accepted": return fire(conn,order,order["courses"][0])
    # Return unused reservations only; food already being prepared is not reusable.
    for c in order["courses"]:
        if c["status"] not in ("held","fired"): continue
        rows=conn.execute("SELECT * FROM reservations WHERE order_id=? AND course_no=?", (id,c["course_no"])).fetchall()
        for r in rows:
            conn.execute("UPDATE ingredients SET qty=qty+? WHERE id=?", (r["qty"],r["ingredient_id"]))
        conn.execute("DELETE FROM reservations WHERE order_id=? AND course_no=?", (id,c["course_no"]))
    return save_order(conn,order)

def set_course(conn,id,n,status):
    order=get_order(conn,id)
    course=course_for(order,n)
    expected={"preparing":"fired","ready":"preparing","served":"ready"}
    if order["status"]!="accepted" or course["status"]!=expected[status]: invalid(course["status"],status)
    from . import kitchen
    kitchen.legacy_transition(conn, order, course, status)
    course["status"]=status
    if status=="ready": course["ready_at"]=now()
    if all(c["status"]=="served" for c in order["courses"]): order["status"]="completed"
    return save_order(conn,order)

def tables(conn):
    result=[]
    for row in conn.execute("SELECT * FROM tables ORDER BY id"):
        active=conn.execute("SELECT id FROM orders WHERE table_id=? AND status IN ('placed','accepted') ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        result.append({**dict(row),"active_order_id":active["id"] if active and row["status"]=="occupied" else None})
    return result

def set_table(conn,id,status):
    if not conn.execute("UPDATE tables SET status=? WHERE id=?", (status,id)).rowcount: missing()
    return lookup(tables(conn),id)

def table_bill(conn, id, pay=False):
    if not conn.execute("SELECT 1 FROM tables WHERE id=?", (id,)).fetchone():
        missing("Table not found")
    orders = [json.loads(r["data"]) for r in conn.execute(
        "SELECT data FROM orders WHERE table_id=? AND status IN ('placed','accepted','completed') ORDER BY id", (id,))]
    orders = [o for o in orders if not o.get("paid_at")]
    merged = {}
    for o in orders:
        for item in o["items"]:
            key = (item["menu_item_id"], item["unit_price"])
            if key not in merged:
                merged[key] = {k:item[k] for k in ("menu_item_id", "name", "unit_price")}
                merged[key].update(qty=0, amount=0)
            merged[key]["qty"] += item["qty"]
            merged[key]["amount"] += item["qty"] * item["unit_price"]
    lines = list(merged.values())
    bill = {"table_id":id,"order_ids":[o["id"] for o in orders],"gst_rate_percent":GST_RATE_BP/100,
            "lines":lines,**gst_breakup(sum(i["amount"] for i in lines)),"paid":pay}
    if pay:
        if not orders:
            raise DomainError(409,{"error":"nothing_to_pay"})
        stamp = now()
        for o in orders:
            o["paid_at"] = stamp
            save_order(conn,o)
        conn.execute("UPDATE tables SET status='cleaning' WHERE id=?",(id,))
    return bill
