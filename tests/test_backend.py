from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
import pytest
from backend import db
from backend.app import app

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH", tmp_path/"test.db")
    with TestClient(app) as c:
        yield c

def post_order(c,key,items,table=1):
    return c.post("/api/orders",json={"idempotency_key":key,"table_id":table,
        "items":[{"menu_item_id":i,"qty":q,"course_no":n} for i,q,n in items]})

def stock(c,id=1):
    return next(i for i in c.get("/api/inventory").json() if i["id"]==id)["qty"]

def test_seed_and_stock(client):
    assert len(client.get("/api/menu").json())==11
    assert len(client.get("/api/tables").json())==6
    assert stock(client)==450
    assert client.get("/api/menu").json()[0]["servings_left"]==3

def test_reservation_and_idempotency(client):
    r=post_order(client,"same",[(1,1,1),(2,1,2)])
    assert r.status_code==201
    assert r.json()["subtotal"]==500 and r.json()["total"]==525
    assert stock(client)==200
    assert client.get("/api/menu").json()[0]["servings_left"]==1
    assert any(a["ingredient_id"]==1 for a in client.get("/api/alerts").json())
    retry=post_order(client,"same",[(1,1,1),(2,1,2)])
    assert retry.status_code==200 and retry.json()==r.json()
    assert stock(client)==200

def test_shared_recipe_conflict_rolls_back(client):
    r=post_order(client,"oversell",[(1,2,1),(2,2,2)])
    assert r.status_code==409
    assert r.json()["error"]=="insufficient_stock"
    assert stock(client)==450
    assert client.get("/api/orders").json()==[]

def test_duplicate_cart_lines_aggregate(client):
    r=post_order(client,"dupes",[(1,2,1),(1,2,2)])
    assert r.status_code==409
    assert stock(client)==450

def test_concurrent_last_stock(client):
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(post_order,client,key,[(1,3,1)],table) for key,table in [("a",1),("b",2)]]
        statuses=sorted(f.result().status_code for f in futures)
    assert statuses==[201,409]
    assert stock(client)==0

def test_cancel_returns_unused_courses(client):
    r=post_order(client,"cancel",[(1,1,1),(2,1,2)])
    id=r.json()["id"]
    assert client.post(f"/api/orders/{id}/accept").status_code==200
    assert client.post(f"/api/orders/{id}/courses/1/status",json={"status":"preparing"}).status_code==200
    assert client.post(f"/api/orders/{id}/cancel").status_code==200
    assert stock(client)==300
    assert client.post(f"/api/orders/{id}/cancel").status_code==409

def test_reject_restores_all(client):
    id=post_order(client,"reject",[(1,1,1)]).json()["id"]
    assert client.post(f"/api/orders/{id}/reject").status_code==200
    assert stock(client)==450

def test_course_lifecycle(client):
    r=post_order(client,"courses",[(1,1,1),(2,1,2),(3,1,2)])
    id=r.json()["id"]
    assert client.post(f"/api/orders/{id}/courses/2/fire").status_code==409
    order=client.post(f"/api/orders/{id}/accept").json()
    assert order["courses"][0]["status"]=="fired"
    assert client.post(f"/api/orders/{id}/accept").status_code==409
    for n in (1,2):
        if n==2:
            order=client.post(f"/api/orders/{id}/courses/2/fire").json()
            assert {h["name"]:h["start_in_min"] for h in order["courses"][1]["hints"]}=={"Paneer Butter Masala":0,"Butter Roti":11}
        for status in ("preparing","ready","served"):
            order=client.post(f"/api/orders/{id}/courses/{n}/status",json={"status":status}).json()
    assert order["status"]=="completed"
    assert client.get("/api/orders?active=true").json()==[]

def test_restock_toggle_and_reset(client):
    assert client.post("/api/menu/1/toggle",json={"manual_off":True}).json()["available"] is False
    assert post_order(client,"off",[(1,1,1)]).status_code==409
    assert client.post("/api/inventory/1/restock",json={"qty":150}).json()["qty"]==600
    assert client.post("/api/menu/1/toggle",json={"manual_off":False}).json()["servings_left"]==4
    assert client.post("/api/reset").json()=={"ok":True}
    assert stock(client)==450

def test_persistence(client):
    order=post_order(client,"persist",[(1,1,1)]).json()
    db.initialize()
    assert client.get(f"/api/orders/{order['id']}").json()==order
    assert stock(client)==300
