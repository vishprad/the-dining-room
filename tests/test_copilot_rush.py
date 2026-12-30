"""Mixed workload replay against a disposable restaurant database."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from math import ceil
from time import perf_counter

import pytest
from tests.test_stress import client, order
from backend import db


def test_copilot_rush_hour(client):
    # A stocked restaurant, not the intentionally tiny demo inventory.
    for ingredient in client.get('/api/inventory').json():
        assert client.post(f"/api/inventory/{ingredient['id']}/restock", json={'qty':10000}).status_code == 200
    initial = {i['id']:i['qty'] for i in client.get('/api/inventory').json()}
    dishes = (1,2,3,6,7,10,11)
    jobs = [(kind,n) for n in range(24) for kind in ('order','eta','forecast','scenario','plan')]

    def execute(job):
        kind,n = job
        started = perf_counter()
        if kind == 'order':
            dish = dishes[n % len(dishes)]
            r = order(client,f'rush-{n}',[(dish,1,1)],n%6+1)
            assert r.status_code == 201, r.text
            oid = r.json()['id']
            assert client.post(f'/api/orders/{oid}/accept').status_code == 200
        elif kind == 'eta':
            r = client.get('/api/menu?include_eta=true')
            assert r.status_code == 200, r.text
            for d in r.json():
                assert d['eta_status'] in ('estimated','uncertain','unavailable')
                if d['eta_status'] == 'estimated':
                    assert d['estimated_wait_min'] >= d['prep_min']
        elif kind == 'forecast':
            r = client.get('/api/copilot/forecast')
            assert r.status_code == 200,r.text
            for i in r.json()['ingredients']:
                assert i['available_qty'] >= 0 and i['reserved_in_window'] >= 0
                assert i['suggested_restock'] >= 0
        elif kind == 'scenario':
            r = client.post('/api/copilot/scenario',json={'station':'stove','pause_min':15,'menu_item_id':2,'new_orders':3})
            assert r.status_code == 200, r.text
            s = r.json()
            assert s['read_only'] and s['scenario_tasks'] == s['baseline_tasks']+3
            assert sum(x['hypothetical'] for x in s['courses']) == 3
            assert all(x['delta_min'] is None or x['delta_min'] >= 0 for x in s['courses'])
        else:
            r = client.get('/api/kitchen/plan')
            assert r.status_code == 200, r.text
            assert all(s['occupied'] <= s['capacity'] for s in r.json()['stations'])
        return kind, (perf_counter()-started)*1000

    t = perf_counter()
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(execute,jobs))
    print(f'Rush: {len(results)} operations / {perf_counter()-t:.2f}s, 12 concurrent workers')
    timings = defaultdict(list)
    for k,ms in results: timings[k].append(ms)
    for kind,ms in timings.items():
        print(f'{kind}: p50={sorted(ms)[ceil(len(ms)*.5)-1]:.0f}ms p95={sorted(ms)[ceil(len(ms)*.95)-1]:.0f}ms max={max(ms):.0f}ms')
    orders = client.get('/api/orders').json()
    assert len(orders) == 24 and all(o['status']=='accepted' for o in orders)
    with db.transaction() as conn:
        expected = dict(initial)
        for o in orders:
            for item in o['items']:
                for recipe in conn.execute('SELECT ingredient_id,qty FROM recipes WHERE menu_id=?',(item['menu_item_id'],)):
                    expected[recipe['ingredient_id']] -= recipe['qty']*item['qty']
    assert {i['id']:i['qty'] for i in client.get('/api/inventory').json()} == expected
    forecast = client.get('/api/copilot/forecast').json()['ingredients']
    assert all(i['reserved_in_window'] == pytest.approx(initial[i['ingredient_id']]-expected[i['ingredient_id']]) for i in forecast)

    # Prove scheduled waiting tasks do not double-book any station.
    tasks = client.get('/api/kitchen/plan').json()['tasks']
    assert len(tasks)==24 and len({t['id'] for t in tasks})==24
    groups = defaultdict(list)
    for task in tasks:
        groups[task['station']].append((datetime.fromisoformat(task['suggested_start_at']),datetime.fromisoformat(task['estimated_finish_at'])))
    for intervals in groups.values():
        intervals.sort()
        assert all(a[1]<=b[0] for a,b in zip(intervals,intervals[1:]))

    # Simultaneous kitchen starts on one station must still admit only one.
    competing = [task for task in tasks if task['station']=='stove']
    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses=list(pool.map(lambda task:client.post(f"/api/kitchen/tasks/{task['id']}/start").status_code,competing))
    assert statuses.count(200)==1 and statuses.count(409)==len(competing)-1
    assert len(client.get('/api/orders').json())==24
    assert {i['id']:i['qty'] for i in client.get('/api/inventory').json()} == expected
    print(f'Stock conservation: {len(expected)} ingredients; station contention: {len(competing)} competing starts, one accepted')


def test_copilot_sold_out_and_recovery_during_rush(client):
    # Deliberately scarce ingredient: only three Paneer Tikka can be made.
    def place_or_read(n):
        if n % 2:
            r=client.get('/api/copilot/forecast'); assert r.status_code==200
            p=next(i for i in r.json()['ingredients'] if i['ingredient_id']==1)
            assert p['available_qty'] + p['reserved_in_window'] == 450
            return None
        return order(client,f'shortage-{n}',[(1,1,1)],n%6+1)
    with ThreadPoolExecutor(max_workers=16) as pool:
        responses=[r for r in pool.map(place_or_read,range(60)) if r is not None]
    assert sum(r.status_code==201 for r in responses)==3
    assert sum(r.status_code==409 for r in responses)==27
    def paneer_dish(): return next(i for i in client.get('/api/menu?include_eta=true').json() if i['id']==1)
    def paneer_forecast(): return next(i for i in client.get('/api/copilot/forecast').json()['ingredients'] if i['ingredient_id']==1)
    assert paneer_dish()['eta_status']=='unavailable'
    assert paneer_forecast()['stockout_in_min']==0
    accepted=[r.json()['id'] for r in responses if r.status_code==201]
    assert client.post(f'/api/orders/{accepted[0]}/reject').status_code==200
    assert paneer_dish()['eta_status']=='estimated'
    assert paneer_forecast()['available_qty']==150 and paneer_forecast()['reserved_in_window']==300
    assert client.post('/api/inventory/1/restock',json={'qty':450}).status_code==200
    assert paneer_forecast()['available_qty']==600
    print('Scarcity replay: 3 orders, 27 safe rejections, live ETA recovered after rejection, forecast updated after restock')


def test_forecast_pins_snapshot_before_reading_clock(client,monkeypatch):
    from backend import copilot, engine, kitchen
    from datetime import timedelta, timezone
    at=datetime(2026,1,1,12,tzinfo=timezone.utc)
    monkeypatch.setattr(engine,'now',lambda:(at+timedelta(seconds=1)).isoformat())
    def racing_clock():
        assert order(client,'snapshot-race',[(1,1,1)]).status_code==201
        return at
    monkeypatch.setattr(kitchen,'clock',racing_clock)
    with db.transaction() as conn:
        f=copilot.forecast(conn)
    i=next(i for i in f['ingredients'] if i['ingredient_id']==1)
    assert i['available_qty']==450 and i['reserved_in_window']==0
    assert next(i for i in client.get('/api/inventory').json() if i['id']==1)['qty']==300
