from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from backend import db, engine, kitchen
from backend.app import app


@pytest.fixture
def live(tmp_path, monkeypatch):
    now = [datetime(2026, 1, 1, 12, tzinfo=timezone.utc)]
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'copilot.db')
    monkeypatch.setattr(kitchen,'clock',lambda: now[0])
    monkeypatch.setattr(engine,'now',lambda: now[0].isoformat())
    with TestClient(app) as client:
        yield client, now


def order(client, dish=2, qty=1, table=1, accept=True):
    r=client.post('/api/orders',json={'table_id':table,'idempotency_key':f't{table}',
        'items':[{'menu_item_id':dish,'qty':qty,'course_no':1}]})
    assert r.status_code==201
    oid=r.json()['id']
    if accept: assert client.post(f'/api/orders/{oid}/accept').status_code==200
    return oid


def paneer(c):
    return next(i for i in c.get('/api/copilot/forecast').json()['ingredients'] if i['name'].lower()=='paneer')


def test_forecast_from_reservations_and_reversal(live):
    c,now=live
    i=paneer(c)
    assert i['stockout_in_min'] is None and i['sample_orders']==0
    oid=order(c,dish=1,accept=False)
    i=paneer(c)
    assert i['available_qty']==300 and i['reserved_in_window']==150
    assert i['stockout_in_min']==60 and i['status']=='low_now' and i['evidence']=='limited'
    assert i['suggested_restock']==350
    assert c.post(f'/api/orders/{oid}/reject').status_code==200
    i=paneer(c)
    assert i['available_qty']==450 and i['sample_orders']==0
    order(c,dish=2,table=2)
    now[0]+=timedelta(minutes=31)
    assert paneer(c)['sample_orders']==0


def test_eta_follows_live_queue_and_uncertainty(live):
    c,now=live
    def eta(): return next(d for d in c.get('/api/menu?include_eta=true').json() if d['id']==2)
    assert eta()['estimated_wait_min']==15
    oid=order(c)
    assert eta()['estimated_wait_min']==30
    task=c.get('/api/kitchen/plan').json()['tasks'][0]
    assert c.post(f"/api/kitchen/tasks/{task['id']}/start").status_code==200
    now[0]+=timedelta(minutes=16)
    assert eta()['estimated_wait_min'] is None and eta()['eta_status']=='uncertain'
    assert c.post(f"/api/kitchen/tasks/{task['id']}/ready").status_code==200
    assert eta()['estimated_wait_min']==15


def test_scenario_changes_no_live_data(live):
    c,now=live
    oid=order(c)
    plan=c.get('/api/kitchen/plan').json()
    inventory=c.get('/api/inventory').json()
    orders=c.get('/api/orders').json()
    r=c.post('/api/copilot/scenario',json={'station':'stove','pause_min':10,'new_orders':2,'menu_item_id':2})
    assert r.status_code==200,r.text
    result=r.json()
    assert result['read_only'] and result['baseline_tasks']==1 and result['scenario_tasks']==3
    assert result['courses'][0]['baseline_min']==15 and result['courses'][0]['scenario_min']==25
    assert [i['scenario_min'] for i in result['courses'][1:]]==[40,55]
    assert c.get('/api/orders').json()==orders
    assert c.get('/api/inventory').json()==inventory
    assert c.get('/api/kitchen/plan').json()==plan
    assert c.post('/api/copilot/scenario',json={'new_orders':11}).status_code==422
    assert c.post('/api/copilot/scenario',json={'pause_min':10}).status_code==422


def test_what_if_cooking_delay(live):
    c,now=live
    oid=order(c)
    task=c.get('/api/kitchen/plan').json()['tasks'][0]
    assert c.post(f"/api/kitchen/tasks/{task['id']}/start").status_code==200
    r=c.post('/api/copilot/scenario',json={'delay_task_id':task['id'],'delay_min':5})
    assert r.status_code==200 and r.json()['courses'][0]['delta_min']==5
    assert c.get('/api/kitchen/plan').json()['tasks'][0]['delay_min']==0
    assert c.post('/api/copilot/scenario',json={'delay_task_id':'bad','delay_min':5}).status_code==409
