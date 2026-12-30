"""API security and authorization checks using isolated test databases."""
import pytest
from fastapi.testclient import TestClient
from backend import db
from backend.app import app


@pytest.fixture
def secured(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'secure.db')
    monkeypatch.setenv('RESTAURANT_STAFF_PASSWORD','test-only-long-password')
    with TestClient(app,raise_server_exceptions=False) as client:
        yield client


def payload(table=4, key='unique', dish=1):
    return {'table_id':table,'idempotency_key':key,'items':[{'menu_item_id':dish,'qty':1,'course_no':1}]}


def test_staff_access_and_customer_isolation(secured):
    c=secured
    assert c.get('/staff').status_code==401
    assert c.get('/staff',auth=('staff','wrong')).status_code==401
    for path in ('/api/orders','/api/inventory','/api/copilot/forecast','/api/kitchen/plan','/api/tables/4/bill'):
        assert c.get(path).status_code==401
    for path in ('/api/reset','/api/tables/4/pay','/api/orders/1/accept','/api/menu/1/toggle','/api/copilot/scenario'):
        assert c.post(path,json={}).status_code==401
    assert c.get('/api/menu').status_code==200
    assert c.post('/api/orders',json=payload()).status_code==403
    assert c.get('/t/4').status_code==200
    assert c.post('/api/orders',json=payload(table=5)).status_code==403
    r=c.post('/api/orders',json=payload()); assert r.status_code==201,r.text
    oid=r.json()['id']; assert c.get(f'/api/orders/{oid}').status_code==200
    assert c.post('/api/orders',json=payload()).status_code==200
    assert c.post('/api/orders',json=payload(dish=3)).status_code==409
    other=TestClient(app,raise_server_exceptions=False)
    try:
        assert other.get('/t/4').status_code==200
        assert other.get(f'/api/orders/{oid}').status_code==404
        assert other.post(f'/api/orders/{oid}/courses/1/fire').status_code==404
        assert other.post('/api/orders',json=payload()).status_code==409
        other.cookies.set('tdr_staff','staff.fake',path='/')
        assert other.post('/api/reset').status_code==401
        other.cookies.delete('tdr_staff')
        assert other.get('/staff',auth=('staff','test-only-long-password')).status_code==200
        assert other.get('/api/inventory').status_code==200
        assert other.post(f'/api/orders/{oid}/accept').status_code==200
        assert other.get(f'/api/orders/{oid}').status_code==200
        assert c.get(f'/api/orders/{oid}').json()['status']=='accepted'
    finally: other.close()


def test_cross_origin_and_request_limits(secured):
    c=secured
    assert c.get('/staff',auth=('staff','test-only-long-password')).status_code==200
    before=c.get('/api/inventory').json()
    assert c.post('/api/reset',headers={'Origin':'https://unrelated.invalid'}).status_code==403
    assert c.post('/api/reset',headers={'Sec-Fetch-Site':'cross-site'}).status_code==403
    assert c.post('/api/recommend',json={'query':'x'*1001}).status_code==422
    assert c.post('/api/recommend',json={'query':'x'*70000}).status_code==413
    assert c.post('/api/orders',json=payload(key='x'*129)).status_code==422
    assert c.post('/api/orders',json={**payload(),'items':[{'menu_item_id':1,'qty':1,'course_no':4}]}).status_code==422
    assert c.get('/api/inventory').json()==before
    assert c.get('/api/menu').headers['x-content-type-options']=='nosniff'
    assert c.get('/api/menu').headers['cache-control']=='no-store'
    assert c.options('/api/reset',headers={'Origin':'https://unrelated.invalid','Access-Control-Request-Method':'POST'}).headers.get('access-control-allow-origin') is None
    assert c.get('/frontend/%2e%2e/backend/seed.json').status_code==404


def test_unprotected_demo_denies_lan_and_dns_rebinding(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'local.db')
    monkeypatch.delenv('RESTAURANT_STAFF_PASSWORD',raising=False)
    with TestClient(app,base_url='http://127.0.0.1',client=('127.0.0.1',41000)) as local:
        assert local.get('/api/menu').status_code==200
        assert local.get('/api/menu',headers={'Host':'unrelated.invalid'}).status_code==403
    with TestClient(app,base_url='http://192.0.2.20',client=('192.0.2.10',41000)) as remote:
        assert remote.get('/api/menu').status_code==403
        assert remote.post('/api/reset').status_code==403
