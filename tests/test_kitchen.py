from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from backend import db, engine, kitchen
from backend.app import app


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "kitchen.db")
    time = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    monkeypatch.setattr(kitchen, "clock", lambda: time[0])
    monkeypatch.setattr(engine, "now", lambda: time[0].isoformat())
    with TestClient(app) as client:
        yield client, time


def order(client, table, items):
    res = client.post("/api/orders", json={"table_id": table, "idempotency_key": f"table-{table}",
        "items": [{"menu_item_id": dish, "qty": qty, "course_no": course} for dish, qty, course in items]})
    assert res.status_code == 201, res.text
    oid = res.json()["id"]
    assert client.post(f"/api/orders/{oid}/accept").status_code == 200
    return oid


def plan(client):
    return client.get("/api/kitchen/plan").json()


def tasks(client):
    return {t["menu_item_id"]: t for t in plan(client)["tasks"]}


def act(client, task, action, **body):
    return client.post(f'/api/kitchen/tasks/{task["id"]}/{action}', json=body or None)


def test_synchronization_and_delay(setup):
    c, time = setup
    oid = order(c, 1, [(2, 1, 1), (3, 2, 1)])
    task = tasks(c)
    assert task[2]["start_in_min"] == 0 and task[3]["start_in_min"] == 11
    assert task[2]["estimated_finish_at"] == task[3]["estimated_finish_at"]
    assert plan(c)["courses"][0]["estimated_finish_gap_min"] == 0
    assert act(c, task[2], "start").status_code == 200
    assert act(c, task[2], "delay", delay_min=5).status_code == 200
    assert tasks(c)[3]["start_in_min"] == 16
    time[0] += timedelta(minutes=16)
    assert act(c, task[3], "start").status_code == 200
    assert act(c, task[2], "delay", delay_min=2).status_code == 200
    assert tasks(c)[3]["started_at"] == time[0].isoformat()
    assert plan(c)["courses"][0]["estimated_finish_gap_min"] == 2
    assert act(c, task[3], "ready").status_code == 200
    assert act(c, task[2], "ready").status_code == 200
    assert c.get(f"/api/orders/{oid}").json()["courses"][0]["status"] == "ready"
    assert c.post(f"/api/orders/{oid}/courses/1/status", json={"status":"served"}).status_code == 200


def test_held_course_and_competing_stations(setup):
    c, time = setup
    oid = order(c, 1, [(2, 1, 1), (3, 1, 2)])
    assert set(tasks(c)) == {2}
    assert c.post(f"/api/orders/{oid}/courses/2/fire").status_code == 200
    assert c.post(f"/api/orders/{oid}/courses/2/fire").status_code == 409
    order(c, 2, [(6, 1, 1)])
    task = tasks(c)
    assert task[6]["start_in_min"] == 15
    assert act(c, task[2], "start").status_code == 200
    assert act(c, task[6], "start").status_code == 409
    time[0] += timedelta(minutes=16)
    assert tasks(c)[2]["action"] == "overdue"
    assert tasks(c)[6]["action"] == "blocked"
    assert act(c, task[2], "ready").status_code == 200
    assert tasks(c)[6]["start_in_min"] == 0


def test_same_station_schedule_and_concurrent_start(setup):
    c, _ = setup
    order(c, 1, [(6, 1, 1), (7, 1, 1)])
    task = tasks(c)
    assert task[6]["estimated_finish_at"] == task[7]["suggested_start_at"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(lambda t: act(c, t, "start").status_code, task.values()))
    assert statuses == [200, 409]
    assert next(s for s in plan(c)["stations"] if s["id"] == "stove")["occupied"] == 1


def test_persistence_cancellation_and_reset(setup):
    c, _ = setup
    oid = order(c, 1, [(2, 1, 1), (3, 1, 1)])
    task = tasks(c)[2]
    assert act(c, task, "start").status_code == 200
    assert act(c, task, "delay", delay_min=3).status_code == 200
    db.initialize()
    assert tasks(c)[2]["delay_min"] == 3
    assert tasks(c)[2]["status"] == "preparing"
    assert c.post(f"/api/orders/{oid}/cancel").status_code == 200
    assert not plan(c)["tasks"]
    assert c.post("/api/reset").status_code == 200
    assert not plan(c)["tasks"]
