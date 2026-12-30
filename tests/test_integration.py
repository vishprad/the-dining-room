import pytest
from fastapi.testclient import TestClient
from backend import db
from backend.app import app
from backend.engine import gst_breakup


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'integration.db')
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize('subtotal,expected', [
    (430, (1075,1075,50,452)), (660,(1650,1650,0,693)),
    (190,(475,475,50,200)), (241,(603,603,-6,253)), (0,(0,0,0,0))])
def test_contract_gst(subtotal, expected):
    bill = gst_breakup(subtotal)
    assert tuple(bill[k] for k in ('cgst_paise','sgst_paise','round_off_paise','total')) == expected


def test_complete_customer_staff_journey(client):
    assert client.get('/t/4').status_code == 200
    assert client.get('/staff').status_code == 200
    menu = client.get('/api/menu').json()
    assert 'paneer' in menu[0]['ingredients'] and 'dairy' in menu[0]['allergens']
    rec = client.post('/api/recommend',json={'query':'spicy veg under 250'}).json()
    assert rec['mode'] == 'rules' and rec['recommendations'] and 'understood' in rec
    dairy = client.post('/api/recommend',json={'query':'allergic to dairy'}).json()
    menu_by_id = {d['id']:d for d in menu}
    assert all('dairy' not in menu_by_id[r['menu_item_id']]['allergens'] for r in dairy['recommendations'])
    payload={'table_id':4,'idempotency_key':'demo','items':[{'menu_item_id':i,'qty':q,'course_no':n} for i,q,n in [(1,1,1),(2,1,2),(3,2,2)]]}
    order=client.post('/api/orders',json=payload).json()
    oid=order['id']
    assert order['subtotal']==580 and order['total']==609
    assert client.post(f'/api/orders/{oid}/accept').status_code==200
    for course in (1,2):
        if course==2: assert client.post(f'/api/orders/{oid}/courses/2/fire').status_code==200
        tasks=client.get('/api/kitchen/plan').json()['tasks']
        assert all(t['course_no']==course for t in tasks)
        for t in tasks:
            assert client.post(f"/api/kitchen/tasks/{t['id']}/start").status_code==200
            assert client.post(f"/api/kitchen/tasks/{t['id']}/ready").status_code==200
        assert client.post(f'/api/orders/{oid}/courses/{course}/status',json={'status':'served'}).status_code==200
    bill=client.get('/api/tables/4/bill').json()
    assert bill['total']==609 and len(bill['lines'])==3 and not bill['paid']
    assert client.post('/api/tables/4/pay').json()['paid']
    assert client.post('/api/tables/4/pay').status_code==409
    assert client.get(f'/api/orders/{oid}').json()['paid_at']
    assert next(t for t in client.get('/api/tables').json() if t['id']==4)['status']=='cleaning'


def test_two_orders_one_bill(client):
    for key in ('a','b'):
        response=client.post('/api/orders',json={'table_id':2,'idempotency_key':key,'items':[{'menu_item_id':3,'qty':1,'course_no':1}]})
        assert response.status_code==201
    bill=client.get('/api/tables/2/bill').json()
    assert len(bill['order_ids'])==2 and len(bill['lines'])==1 and bill['lines'][0]['qty']==2
    assert bill['total']==84
