"""CPU-only daily demand learning and recipe-level replenishment planning."""
import csv
import io
import json
import math
import random
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

from . import engine

IST = timezone(timedelta(hours=5, minutes=30))
MIN_DAYS = 28


def today_local():
    return datetime.now(IST).date()


def dates(start, end):
    return [start + timedelta(days=i) for i in range((end-start).days+1)]


def import_history(conn, content, today=None):
    """Replace history atomically only after validating a complete daily panel."""
    today = today or today_local()
    menu = {r[0] for r in conn.execute("SELECT id FROM menu")}
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if reader.fieldnames != ["date", "menu_item_id", "qty"]:
        raise ValueError("CSV header must be date,menu_item_id,qty")
    rows = {}
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError("Every CSV row must have exactly three columns")
        try:
            day = date.fromisoformat(row["date"])
            ident, qty = int(row["menu_item_id"]), int(row["qty"])
        except (ValueError, TypeError):
            raise ValueError("Invalid date, menu ID or integer quantity") from None
        if day >= today or day < today-timedelta(days=365) or ident not in menu or not 0 <= qty <= 100000:
            raise ValueError("Use known menu IDs, past dates within 365 days and quantities 0–100000")
        if (day, ident) in rows:
            raise ValueError("Duplicate date/menu item")
        rows[day, ident] = qty
    if not rows:
        raise ValueError("CSV is empty")
    days = dates(min(d for d,i in rows), max(d for d,i in rows))
    if len(days) < MIN_DAYS or len(rows) != len(days)*len(menu):
        raise ValueError("Provide at least 28 consecutive days with every menu item, including zero-sales rows")
    conn.execute("DELETE FROM demand_history")
    conn.executemany("INSERT INTO demand_history VALUES (?,?,?)",
                     [(d.isoformat(), i, q) for (d,i),q in rows.items()])
    return {"days":len(days), "rows":len(rows), "start":str(days[0]), "end":str(days[-1])}


def live_sales(conn, today):
    """Retained reservations represent demand already removed from available stock."""
    output = defaultdict(lambda: defaultdict(int))
    for row in conn.execute("""SELECT o.data, o.created_at, r.course_no FROM orders o
        JOIN (SELECT DISTINCT order_id, course_no FROM reservations) r ON r.order_id=o.id
        WHERE o.created_at >= ?""",
        (datetime.combine(today-timedelta(days=365), datetime.min.time(), IST).astimezone(timezone.utc).isoformat(),)):
        day = datetime.fromisoformat(row["created_at"]).astimezone(IST).date()
        if day > today:
            continue
        for item in json.loads(row["data"])["items"]:
            if item["course_no"] == row["course_no"]:
                output[day][item["menu_item_id"]] += item["qty"]
    return output


def history(conn, menu, today, mode, live):
    if mode == "demo":
        rnd = random.Random(42)
        ds = dates(today-timedelta(days=84), today-timedelta(days=1))
        return ds, {i:[max(0, round((8+i%7*2) * (1.45 if d.weekday()>=4 else 0.85)
                     + (n/84)*3 + rnd.gauss(0,2))) for n,d in enumerate(ds)] for i in menu}, "synthetic_demo"
    imported = defaultdict(dict)
    for r in conn.execute("SELECT * FROM demand_history ORDER BY day"):
        imported[date.fromisoformat(r["day"])][r["menu_id"]] = r["qty"]
    combined = {d:vals for d,vals in imported.items()}
    last_import = max(imported, default=date.min)
    # Imported dates are authoritative; live days after them are added without guessing missing days.
    for d, vals in live.items():
        if last_import < d < today:
            combined[d] = vals
    if not combined:
        return [], {}, "no_history"
    end = max(combined)
    start = end
    while start-timedelta(days=1) in combined and (end-start).days < 180:
        start -= timedelta(days=1)
    ds = dates(start,end)
    source = "imported_and_live" if imported and any(d>last_import for d in ds) else "imported" if imported and end<=last_import else "live_orders"
    return ds, {i:[combined[d].get(i,0) for d in ds] for i in menu}, source


def features(day, past, scale):
    return [1.0] + [float(day.weekday()==i) for i in range(6)] + [
        past[-1]/scale, past[-7]/scale, sum(past[-7:])/(7*scale)]


def solve(a, b):
    """Small ridge system solved with partial pivoting, no external ML dependency."""
    n = len(b)
    m = [list(row)+[v] for row,v in zip(a,b)]
    for i in range(n):
        p = max(range(i,n), key=lambda j:abs(m[j][i]))
        m[i],m[p] = m[p],m[i]
        pivot = m[i][i]
        m[i] = [x/pivot for x in m[i]]
        for j in range(n):
            if j != i:
                f = m[j][i]
                m[j] = [x-f*y for x,y in zip(m[j],m[i])]
    return [row[-1] for row in m]


def fit(ds, ys):
    scale = max(1, sum(ys)/len(ys))
    x = [features(ds[j],ys[:j],scale) for j in range(7,len(ys))]
    y = [v/scale for v in ys[7:]]
    n = len(x[0])
    a = [[sum(t[i]*t[j] for t in x)+(0.3 if i==j else 0) for j in range(n)] for i in range(n)]
    b = [sum(t[i]*v for t,v in zip(x,y)) for i in range(n)]
    return solve(a,b),scale


def predict(model, day, past):
    if model is None:
        return float(past[-7])
    weights,scale = model
    return max(0.0, scale*sum(w*x for w,x in zip(weights,features(day,past,scale))))


@lru_cache(maxsize=128)
def train(ds, ys):
    """Compare learned ridge and seasonal naive on the same chronological holdout."""
    cutoff = len(ys)-min(14,max(7,len(ys)//4))
    errors = {"ridge":[], "seasonal_naive":[]}
    ridge = fit(ds[:cutoff],ys[:cutoff])
    for j in range(cutoff,len(ys)):
        # One-step predictions use only preceding observed values.
        for name,model in (("ridge",ridge),("seasonal_naive",None)):
            errors[name].append(abs(predict(model,ds[j],ys[:j])-ys[j]))
    metrics = {name:sum(e)/len(e) for name,e in errors.items()}
    winner = min(metrics,key=metrics.get)
    final = fit(ds,ys) if winner=="ridge" else None
    return winner,final,metrics,len(ys)-cutoff


def forecast(conn, mode="real", horizon=3, today=None):
    today = today or today_local()
    menu = {r["id"]: {**json.loads(r["data"]), "manual_off":r["manual_off"]}
            for r in conn.execute("SELECT * FROM menu")}
    live = live_sales(conn,today)
    ds, series, source = history(conn,menu,today,mode,live)
    ready = len(ds)>=MIN_DAYS and (today-ds[-1]).days<=7
    out = {"source":source,"history_days":len(ds),"history_end":str(ds[-1]) if ds else None,
           "ready":ready,"as_of":str(today),"horizon_days":horizon,
           "dates":[str(d) for d in dates(today,today+timedelta(days=horizon-1))],
           "dishes":[],"ingredients":[], "metrics":None}
    demand = defaultdict(lambda:[0.0]*horizon)
    drivers = defaultdict(list)
    metrics = defaultdict(list)
    recipes = defaultdict(list)
    for r in conn.execute("SELECT * FROM recipes"):
        recipes[r["menu_id"]].append((r["ingredient_id"],r["qty"]))
    if ready:
        for ident, dish in menu.items():
            ys = tuple(series[ident])
            winner, model, mae, validation_days = train(tuple(ds),ys)
            for k,v in mae.items(): metrics[k].append(v)
            metrics["selected"].append(mae[winner])
            past = list(ys)
            future = []
            for day in dates(ds[-1]+timedelta(days=1),today+timedelta(days=horizon-1)):
                prediction = predict(model,day,past)
                past.append(prediction)
                if day>=today:
                    future.append(prediction)
                    if day==today:
                        future[-1] = max(0,prediction-live[today].get(ident,0))
            if dish["manual_off"]: future = [0.0]*horizon
            out["dishes"].append({"id":ident,"name":dish["name"],"method":winner,
                "today_reserved":live[today].get(ident,0),"daily_servings":[round(v,2) for v in future],
                "validation_mae":round(mae[winner],2)})
            for ingredient,qty in recipes[ident]:
                amounts = [v*qty for v in future]
                demand[ingredient] = [a+b for a,b in zip(demand[ingredient],amounts)]
                drivers[ingredient].append({"dish":dish["name"],"qty":round(sum(amounts),2)})
        out["metrics"] = {k+"_mae":round(sum(v)/len(v),3) for k,v in metrics.items()}
        out["metrics"]["validation_days"] = validation_days
    for item in engine.inventory(conn):
        ident,stock,threshold = item["id"],item["qty"],item["threshold"]
        row = {"id":ident,"name":item["name"],"unit":item["unit"],"available":stock,"threshold":threshold,
               "status":"low_now" if stock<=threshold else "unknown","demand":None,"restock":None,
               "stockout_date":None,"projected":None,"drivers":[]}
        if ready:
            totals = demand[ident]
            cumulative = 0
            stockout = None
            for d,v in zip(out["dates"],totals):
                cumulative+=v
                if cumulative>stock and stockout is None: stockout=d
            projected = stock-cumulative
            excess = cumulative>0 and stock>2*cumulative+threshold
            row.update(demand=round(cumulative,2),projected=round(projected,2),
                restock=max(0,math.ceil(cumulative+threshold-stock)),stockout_date=stockout,
                status="low_now" if stock<=threshold else "shortage" if stockout else "buffer_risk" if projected<threshold else "excess" if excess else "stable",
                daily_demand=[round(x,2) for x in totals],
                drivers=sorted(drivers[ident],key=lambda x:-x["qty"])[:3])
        out["ingredients"].append(row)
    return out
