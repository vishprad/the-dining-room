from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from backend import db, forecasting
from backend.app import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path/"forecast.db")
    with TestClient(app) as c:
        yield c


def csv_data(days=56):
    today=forecasting.today_local()
    return "date,menu_item_id,qty\n"+"\n".join(
        f"{today-timedelta(days=days-n)},{i},{4+i+(3 if (today-timedelta(days=days-n)).weekday()>=4 else 0)}"
        for n in range(days) for i in range(1,12))


def test_demo_and_real_are_separate(client):
    real=client.get("/api/forecast").json()
    assert not real["ready"]
    assert all(i["demand"] is None for i in real["ingredients"])
    initial=client.get("/api/inventory").json()
    demo=client.get("/api/forecast?mode=demo&horizon=7").json()
    assert demo["ready"] and demo["source"]=="synthetic_demo"
    assert len(demo["dishes"])==11 and len(demo["dates"])==7
    assert all(i["restock"]>=0 for i in demo["ingredients"])
    assert client.get("/api/inventory").json()==initial
    assert not client.get("/api/forecast").json()["ready"]
    assert client.get("/staff/forecast.html").status_code==200


def test_history_import_forecast_orders_and_deliveries(client):
    data=csv_data()
    assert client.post("/api/forecast/history",json={"csv":data}).status_code==200
    f=client.get("/api/forecast?horizon=3").json()
    assert f["ready"] and f["source"]=="imported" and f["history_days"]==56
    assert f["metrics"]["validation_days"]==14
    assert f["metrics"]["seasonal_naive_mae"]==0
    assert all(d["method"]=="seasonal_naive" for d in f["dishes"])
    paneer=lambda result:next(i for i in result["ingredients"] if i["id"]==1)
    before=paneer(f)
    order=client.post("/api/orders",json={"idempotency_key":"f1","table_id":1,
        "items":[{"menu_item_id":1,"qty":1,"course_no":1}]})
    assert order.status_code==201,order.text
    after=paneer(client.get("/api/forecast").json())
    with db.transaction() as conn:
        used=conn.execute("SELECT qty FROM recipes WHERE menu_id=1 AND ingredient_id=1").fetchone()[0]
    assert after["available"]==before["available"]-used
    assert after["demand"]==pytest.approx(before["demand"]-used)
    # Reserving an order changes available and remaining demand equally: no double count.
    assert after["restock"]==before["restock"]
    assert client.post(f"/api/orders/{order.json()['id']}/reject").status_code==200
    assert paneer(client.get("/api/forecast").json())==before
    assert client.post("/api/inventory/1/restock",json={"qty":1000}).status_code==200
    assert paneer(client.get("/api/forecast").json())["restock"]==max(0,before["restock"]-1000)


def test_invalid_import_atomic_and_bounds(client):
    data=csv_data()
    assert client.post("/api/forecast/history",json={"csv":data}).status_code==200
    for bad in ("date,menu_item_id,qty\n",data+"\n"+data.splitlines()[1],data.rsplit("\n",1)[0],data.replace(",1,5",",99,5",1)):
        response=client.post("/api/forecast/history",json={"csv":bad})
        assert response.status_code==422,response.text
    assert client.get("/api/forecast").json()["history_days"]==56
    assert client.get("/api/forecast?horizon=0").status_code==422
    assert client.get("/api/forecast?mode=invalid").status_code==422
    assert client.post("/api/reset").status_code==200
    assert not client.get("/api/forecast").json()["ready"]


def test_ridge_is_real_trained_model():
    today=forecasting.today_local()
    ds=tuple(forecasting.dates(today-timedelta(days=84),today-timedelta(days=1)))
    ys=tuple(10+i*.6+(4 if d.weekday()>=4 else 0) for i,d in enumerate(ds))
    winner,model,metrics,n=forecasting.train(ds,ys)
    assert winner=="ridge"
    assert model is not None and len(model[0])==10
    assert metrics["ridge"]<metrics["seasonal_naive"] and n==14


def test_forecast_protected(client,monkeypatch):
    monkeypatch.setenv("RESTAURANT_STAFF_PASSWORD","only-for-test")
    assert client.get("/api/forecast").status_code==401
    assert client.post("/api/forecast/history",json={"csv":csv_data()}).status_code==401
    assert client.get("/staff/forecast.html").status_code==401
    assert client.get("/staff/forecast.html",auth=("staff","only-for-test")).status_code==200
    assert client.get("/api/forecast").status_code==200


def test_cart_holds_are_not_sales_and_reset_clears_both(client):
    assert client.post("/api/forecast/history",json={"csv":csv_data()}).status_code==200
    before=client.get("/api/forecast").json()
    holder="test-cart-123"
    hold={"holder":holder,"table_id":1,"items":[{"menu_item_id":1,"qty":2}]}
    assert client.put("/api/holds",json=hold).status_code==200
    after=client.get("/api/forecast").json()
    assert after["ingredients"]==before["ingredients"]
    assert after["dishes"]==before["dishes"]
    assert client.post("/api/reset").status_code==200
    with db.transaction() as conn:
        assert conn.execute("SELECT COUNT(*) FROM demand_history").fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM cart_holds").fetchone()[0]==0
