"""Deterministic, station-aware rolling schedule over persisted order tasks."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import ceil

from . import engine

# One modeled worker/task per station. Batch size is a demo assumption.
STATIONS = {"stove": "Stove", "tandoor": "Tandoor", "cold": "Cold / plating"}
STATION_BY_DISH = {1: "tandoor", 2: "stove", 3: "tandoor", 4: "stove", 5: "tandoor",
                   6: "stove", 7: "stove", 8: "stove", 9: "stove", 10: "cold", 11: "cold"}


def clock():
    return datetime.now(timezone.utc)


def parse(stamp):
    return datetime.fromisoformat(stamp)


def ensure_tasks(conn, order, course):
    """Existing fired orders can be read without a schema migration."""
    if "kitchen_tasks" in course:
        return course["kitchen_tasks"]
    dishes = {d["id"]: d for d in engine.menu(conn)}
    state = {"preparing": "preparing", "ready": "ready", "served": "ready"}.get(course["status"], "waiting")
    tasks = []
    for index, item in enumerate(order["items"]):
        if item["course_no"] != course["course_no"]:
            continue
        dish = dishes[item["menu_item_id"]]
        batch = 2 if dish["id"] == 3 else 1
        tasks.append({"id": f'{order["id"]}-{index}', "menu_item_id": dish["id"],
                      "name": item["name"], "qty": item["qty"],
                      "station": STATION_BY_DISH.get(dish["id"], "stove"),
                      "duration_min": dish["prep_min"] * ceil(item["qty"] / batch),
                      "status": state, "started_at": course.get("fired_at") if state == "preparing" else None,
                      "finished_at": course.get("ready_at") if state == "ready" else None, "delay_min": 0})
    course["kitchen_tasks"] = tasks
    return tasks


def courses(conn):
    result = []
    for order in engine.list_orders(conn, active=True):
        if order["status"] != "accepted":
            continue
        for course in order["courses"]:
            if course["status"] in ("fired", "preparing"):
                result.append((order, course, ensure_tasks(conn, order, course)))
    return sorted(result, key=lambda row: (row[1]["fired_at"], row[0]["id"], row[1]["course_no"]))


def plan(conn, at=None, *, rows=None, station_pauses=None):
    at = at or clock()
    rows = courses(conn) if rows is None else rows
    station_pauses = station_pauses or {}
    available = {s: at + timedelta(minutes=station_pauses.get(s, 0)) for s in STATIONS}
    occupied = defaultdict(list)
    times = {}
    for order, course, tasks in rows:
        for t in tasks:
            if t["status"] == "preparing":
                station = t["station"]
                occupied[station].append(t["id"])
                start = parse(t["started_at"])
                finish = start + timedelta(minutes=t["duration_min"] + t["delay_min"])
                # Never assume an overdue cook has freed a station.
                if finish <= at or available[station] is None:
                    available[station] = None
                else:
                    available[station] = max(available[station], finish)
                times[t["id"]] = (start, finish if finish > at else None)
            elif t["status"] == "ready":
                times[t["id"]] = (None, parse(t["finished_at"]) if t["finished_at"] else None)
    output, summaries = [], []
    for order, course, tasks in rows:
        groups = defaultdict(list)
        for t in tasks:
            if t["status"] == "waiting":
                groups[t["station"]].append(t)
        blocked = any(available[s] is None for s in groups) or any(
            t["status"] == "preparing" and times[t["id"]][1] is None for t in tasks)
        if blocked:
            # Keep earlier course priority even on other required stations.
            for station in groups:
                available[station] = None
        else:
            loads = {s: timedelta(minutes=sum(t["duration_min"] for t in ts)) for s, ts in groups.items()}
            finish = max([at] + [available[s] + loads[s] for s in groups] +
                         [times[t["id"]][1] for t in tasks if t["status"] == "preparing"])
            for station, ts in groups.items():
                cursor = finish - loads[station]
                for t in ts:
                    end = cursor + timedelta(minutes=t["duration_min"])
                    times[t["id"]] = (cursor, end)
                    cursor = end
                available[station] = cursor
        ends = []
        for t in tasks:
            start, finish = times.get(t["id"], (None, None))
            if finish is not None:
                ends.append(finish)
            seconds = (start - at).total_seconds() if start else None
            action = {"ready": "ready", "preparing": "overdue" if finish is None else "preparing"}.get(t["status"])
            if action is None:
                action = "blocked" if start is None else ("start_now" if seconds <= 0 else "waiting")
            output.append({**t, "order_id": order["id"], "table_id": order["table_id"],
                           "course_no": course["course_no"], "action": action,
                           "suggested_start_at": start.isoformat() if start and t["status"] == "waiting" else None,
                           "estimated_finish_at": finish.isoformat() if finish else None,
                           "start_in_min": max(0, ceil(seconds / 60)) if seconds is not None and t["status"] == "waiting" else None,
                           "can_start": t["status"] == "waiting" and not occupied[t["station"]]})
        gap = (max(ends) - min(ends)).total_seconds() / 60 if len(ends) == len(tasks) and ends else None
        summaries.append({"order_id": order["id"], "course_no": course["course_no"], "table_id": order["table_id"],
                          "estimated_finish_gap_min": round(gap, 2) if gap is not None else None,
                          "estimated_finish_at": max(ends).isoformat() if gap is not None else None})
    return {"generated_at": at.isoformat(), "stations": [{"id": s, "name": label, "capacity": 1,
             "occupied": len(occupied[s])} for s, label in STATIONS.items()], "tasks": output, "courses": summaries}


def change_task(conn, task_id, action, delay_min=0):
    rows = courses(conn)
    for order, course, tasks in rows:
        for t in tasks:
            if t["id"] != task_id:
                continue
            expected = "waiting" if action == "start" else "preparing"
            if t["status"] != expected:
                engine.invalid(t["status"], action)
            if action == "start":
                if any(other["station"] == t["station"] and other["status"] == "preparing"
                       for _, _, ts in rows for other in ts):
                    raise engine.DomainError(409, {"error": "station_busy", "station": t["station"]})
                t.update(status="preparing", started_at=engine.now())
                course["status"] = "preparing"
            elif action == "ready":
                t.update(status="ready", finished_at=engine.now())
                if all(other["status"] == "ready" for other in tasks):
                    course.update(status="ready", ready_at=engine.now())
            else:
                t["delay_min"] += delay_min
            course["kitchen_mode"] = "task"
            engine.save_order(conn, order)
            return plan(conn)
    engine.missing("Active kitchen task not found")


def legacy_transition(conn, order, course, status):
    """Preserve the old frontend course actions without bypassing task capacity."""
    if status == "served":
        return
    if course.get("kitchen_mode") == "task":
        raise engine.DomainError(409, {"error": "use_task_actions"})
    tasks = ensure_tasks(conn, order, course)
    if status == "preparing":
        stations = [t["station"] for t in tasks]
        busy = {t["station"] for _, _, ts in courses(conn) for t in ts if t["status"] == "preparing"}
        if len(set(stations)) != len(stations) or busy.intersection(stations):
            raise engine.DomainError(409, {"error": "station_busy", "detail": "Use individual kitchen task actions"})
        for t in tasks:
            t.update(status="preparing", started_at=engine.now())
    elif status == "ready":
        for t in tasks:
            t.update(status="ready", finished_at=engine.now())
    course["kitchen_mode"] = "legacy"
