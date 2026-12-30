"""Stress and regression tests. Every test uses a disposable SQLite file."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
import pytest
from fastapi.testclient import TestClient
from backend import db
from backend.app import app

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"stress.db")
    with TestClient(app,raise_server_exceptions=False) as c:
        yield c

def order(c,key,items,table=1):
    return c.post("/api/orders",json={"table_id":table,"idempotency_key":key,
        "items":[{"menu_item_id":id,"qty":qty,"course_no":course} for id,qty,course in items]})

def stock(c,id):
    return next(i["qty"] for i in c.get("/api/inventory").json() if i["id"]==id)

def test_60_simultaneous_orders(client):
    start=perf_counter()
    with ThreadPoolExecutor(max_workers=24) as pool:
        responses=list(pool.map(lambda n: order(client,f"race-{n}",[(1,1,1)],n%6+1),range(60)))
    counts={code:sum(r.status_code==code for r in responses) for code in (201,409,500)}
    print(f"60 contending requests: {counts}, {perf_counter()-start:.2f}s")
    assert counts=={201:3,409:57,500:0}
    assert stock(client,1)==0
    assert len(client.get("/api/orders").json())==3

def test_40_identical_retries(client):
    with ThreadPoolExecutor(max_workers=20) as pool:
        responses=list(pool.map(lambda _:order(client,"same-key",[(1,1,1)]),range(40)))
    assert sum(r.status_code==201 for r in responses)==1
    assert sum(r.status_code==200 for r in responses)==39
    assert len({r.json()["id"] for r in responses})==1
    assert stock(client,1)==300

def test_mixed_dishes_compete_for_chicken(client):
    with ThreadPoolExecutor(max_workers=12) as pool:
        responses=list(pool.map(lambda n:order(client,f"chicken-{n}",[(5 if n%2 else 8,1,1)]),range(30)))
    assert sum(r.status_code==201 for r in responses)==1
    assert sum(r.status_code==409 for r in responses)==29
    assert stock(client,3)==90
    assert not next(d for d in client.get("/api/menu").json() if d["id"]==5)["available"]
    assert not next(d for d in client.get("/api/menu").json() if d["id"]==8)["available"]

def test_concurrent_accept_and_reject(client):
    id=order(client,"race",[(1,1,1)]).json()["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(lambda s:client.post(f"/api/orders/{id}/{s}").status_code,["accept","reject"]))
    assert sorted(statuses)==[200,409]
    state=client.get(f"/api/orders/{id}").json()["status"]
    assert stock(client,1)==(450 if state=="rejected" else 300)

def test_rapid_restock_and_orders(client):
    def operation(n):
        if n%2: return client.post("/api/inventory/1/restock",json={"qty":150})
        return order(client,f"mixed-{n}",[(1,1,1)])
    with ThreadPoolExecutor(max_workers=16) as pool:
        responses=list(pool.map(operation,range(40)))
    accepted=sum(r.status_code==201 for r in responses)
    assert all(r.status_code in (200,201,409) for r in responses)
    assert stock(client,1)==450+20*150-accepted*150

def test_invalid_ids_and_cart(client):
    assert client.get("/api/orders/999").status_code==404
    assert order(client,"bad-table",[(1,1,1)],999).status_code==404
    assert order(client,"bad-menu",[(999,1,1)]).status_code==404
    assert order(client,"bad-qty",[(1,0,1)]).status_code==422
    assert order(client,"empty",[]).status_code==422
    assert stock(client,1)==450

def test_oversized_integer_inputs(client):
    giant=2**80
    assert client.get(f"/api/orders/{giant}").status_code in (404,422)
    assert order(client,"oversized-table",[(1,1,1)],giant).status_code in (404,422)
    assert order(client,"oversized-course",[(1,1,giant)]).status_code==422
    assert stock(client,1)==450

def test_nonfinite_and_excessive_restock(client):
    for value in ("1e309","NaN","Infinity","1e308"):
        response=client.post("/api/inventory/1/restock",content='{"qty":'+value+'}',headers={"Content-Type":"application/json"})
        assert response.status_code==422, (value,response.status_code)
    assert stock(client,1)==450

def test_stock_conservation_after_rejects(client):
    with ThreadPoolExecutor(max_workers=16) as pool:
        responses=list(pool.map(lambda n:order(client,f"cancel-{n}",[(1,1,1)]),range(20)))
    ids=[r.json()["id"] for r in responses if r.status_code==201]
    assert len(ids)==3
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda id:client.post(f"/api/orders/{id}/reject"),ids*2))
    assert [r.status_code for r in results].count(200)==3
    assert [r.status_code for r in results].count(409)==3
    assert stock(client,1)==450
