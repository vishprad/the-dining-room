"""Cart holds: adding to the cart keeps the ingredients for that customer for a few minutes.

Seed facts used here: Paneer 450 g. Paneer Tikka (id 1) uses 150 g -> 3 servings.
Paneer Butter Masala (id 2) uses 100 g -> 4 servings. Both share the paneer.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend import db, engine
from backend.app import app

A, B, C = "cartAAAAAAAA", "cartBBBBBBBB", "cartCCCCCCCC"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    with TestClient(app) as c:
        yield c


def hold(c, holder, items, table=1):
    return c.put("/api/holds", json={"holder": holder, "table_id": table,
                                     "items": [{"menu_item_id": i, "qty": q} for i, q in items]})


def dish(c, id, holder=None):
    url = "/api/menu" + (f"?holder={holder}" if holder else "")
    return next(d for d in c.get(url).json() if d["id"] == id)


def order(c, holder, items, key, table=1):
    return c.post("/api/orders", json={"idempotency_key": key, "table_id": table, "holder": holder,
                                       "items": [{"menu_item_id": i, "qty": q, "course_no": 1} for i, q in items]})


def test_hold_hides_stock_from_others_but_not_from_me(client):
    r = hold(client, A, [(1, 2)])
    assert r.status_code == 200 and r.json()["items"] == [{"menu_item_id": 1, "qty": 2}]
    assert r.json()["expires_in"] == engine.HOLD_SECONDS
    assert dish(client, 1, A)["servings_left"] == 3          # my own hold still counts as mine
    other = dish(client, 1, B)
    assert other["servings_left"] == 1 and other["reserved_elsewhere"] == 2


def test_shared_ingredient_reduces_the_other_paneer_dish(client):
    hold(client, A, [(1, 2)])                                 # holds 300 g of the 450 g paneer
    pbm = dish(client, 2, B)
    assert pbm["servings_left"] == 1                          # 150 g left -> 1 Paneer Butter Masala
    assert pbm["reserved_elsewhere"] == 3


def test_last_servings_go_to_the_first_cart(client):
    assert hold(client, A, [(1, 3)]).json()["items"] == [{"menu_item_id": 1, "qty": 3}]
    late = hold(client, B, [(1, 1)]).json()
    assert late["items"] == [] and late["shortfalls"][0]["max_available"] == 0
    assert dish(client, 1, B)["available"] is False


def test_simultaneous_adds_never_hold_more_than_exists(client):
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda h: hold(client, h, [(1, 2)]).json(), [A, B, C]))
    held = sum(i["qty"] for r in results for i in r["items"])
    assert held == 3                                          # only 3 Paneer Tikka can exist


def test_removing_from_cart_releases_for_others(client):
    hold(client, A, [(1, 3)])
    assert dish(client, 1, B)["servings_left"] == 0
    hold(client, A, [])                                       # cart emptied
    assert dish(client, 1, B)["servings_left"] == 3


def test_expired_hold_comes_back(client, monkeypatch):
    hold(client, A, [(1, 3)])
    real = engine.time.time
    monkeypatch.setattr(engine.time, "time", lambda: real() + engine.HOLD_SECONDS + 1)
    assert dish(client, 1, B)["servings_left"] == 3
    assert hold(client, B, [(1, 1)]).json()["items"] == [{"menu_item_id": 1, "qty": 1}]


def test_holder_can_order_what_they_hold_others_cannot(client):
    hold(client, A, [(1, 3)])
    blocked = order(client, B, [(1, 1)], "b1", table=2)
    assert blocked.status_code == 409 and blocked.json()["error"] == "insufficient_stock"
    mine = order(client, A, [(1, 3)], "a1")
    assert mine.status_code == 201
    assert client.get("/api/menu").json()[0]["servings_left"] == 0   # now really sold out
    with db.transaction() as conn:                            # the hold turned into the order
        assert conn.execute("SELECT COUNT(*) FROM cart_holds").fetchone()[0] == 0


def test_one_cart_cannot_hold_more_than_the_cap(client):
    r = hold(client, A, [(3, 20)]).json()                     # 20 Butter Roti
    assert r["items"] == [{"menu_item_id": 3, "qty": engine.MAX_HELD_PER_DISH}]
    assert r["shortfalls"][0]["reason"] == "limit"


def test_staff_view_and_alerts_use_real_stock(client):
    hold(client, A, [(1, 3)])
    assert client.get("/api/menu").json()[0]["servings_left"] == 3   # no holder -> physical stock
    paneer = next(i for i in client.get("/api/inventory").json() if i["name"] == "Paneer")
    assert paneer["qty"] == 450                                # holds never touch real stock


def test_reset_clears_holds(client):
    hold(client, A, [(1, 3)])
    client.post("/api/reset")
    assert dish(client, 1, B)["servings_left"] == 3


def test_protected_cart_cannot_be_impersonated(client, monkeypatch):
    monkeypatch.setenv("RESTAURANT_STAFF_PASSWORD", "test-only")
    assert hold(client, A, [(1, 3)]).status_code == 403
    assert client.get("/t/1").status_code == 200
    assert hold(client, A, [(1, 3)], table=2).status_code == 403
    assert hold(client, A, [(1, 3)]).status_code == 200
    with TestClient(app) as other:
        assert other.get("/t/1").status_code == 200
        assert dish(other, 1, A)["servings_left"] == 0
        assert hold(other, A, []).status_code == 200
        assert dish(other, 1, A)["servings_left"] == 0
        assert order(other, A, [(1, 1)], "blocked").status_code == 409
    assert order(client, A, [(1, 3)], "owned").status_code == 201


def test_card_and_customer_photos(client):
    assert client.get("/card/4").status_code == 200
    assert client.get("/card/999").status_code == 404
    assert client.get("/frontend/customer/img/dish-1.jpg").headers["content-type"] == "image/jpeg"
