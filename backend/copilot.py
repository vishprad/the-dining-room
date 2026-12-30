"""Read-only operations analytics over live reservations and the kitchen planner."""
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
from math import ceil

from . import engine, kitchen


def forecast(conn, at=None, window_min=30, horizon_min=60):
    # A deferred SQLite transaction takes its snapshot on the first table read.
    # Pin it before sampling time so a concurrent order cannot appear in stock
    # while its later timestamp excludes it from the reservation window.
    if at is None:
        conn.execute("SELECT id FROM orders LIMIT 1").fetchone()
        at = kitchen.clock()
    cutoff = at - timedelta(minutes=window_min)
    demand = defaultdict(float)
    samples = defaultdict(set)
    for row in conn.execute("""SELECT r.ingredient_id, r.qty, r.order_id, o.created_at
        FROM reservations r JOIN orders o ON o.id=r.order_id
        WHERE o.created_at >= ? AND o.created_at <= ?""", (cutoff.isoformat(), at.isoformat())):
        demand[row['ingredient_id']] += row['qty']
        samples[row['ingredient_id']].add(row['order_id'])
    results = []
    for item in engine.inventory(conn):
        ident, stock, threshold = item['id'], item['qty'], item['threshold']
        rate = demand[ident] / window_min
        sample_count = len(samples[ident])
        threshold_in = 0 if stock <= threshold else ceil((stock-threshold)/rate) if rate else None
        stockout_in = 0 if stock <= 0 else ceil(stock/rate) if rate else None
        projected = max(0, stock-rate*horizon_min)
        results.append({'ingredient_id':ident, 'name':item['name'], 'unit':item['unit'],
            'available_qty':stock, 'threshold':threshold, 'reserved_in_window':round(demand[ident], 2),
            'sample_orders':sample_count, 'rate_per_min':round(rate, 4),
            'projected_available':round(projected, 2) if rate else None,
            'threshold_in_min':threshold_in, 'stockout_in_min':stockout_in,
            'suggested_restock':ceil(max(0, threshold+rate*horizon_min-stock)),
            'status':'low_now' if stock <= threshold else 'risk' if threshold_in is not None and threshold_in <= horizon_min else 'stable' if rate else 'no_history',
            'evidence':'limited' if sample_count < 3 else 'recent_orders'})
    return {'as_of':at.isoformat(), 'window_min':window_min, 'horizon_min':horizon_min,
            'method':'recent net reservations; constant demand assumption', 'ingredients':results}


def hypothetical(dish, quantity, ident, at):
    """Construct an in-memory course, not an order or stock reservation."""
    station = kitchen.STATION_BY_DISH.get(dish['id'], 'stove')
    batch = 2 if dish['id'] == 3 else 1
    task = {'id':f'preview-{ident}', 'menu_item_id':dish['id'], 'name':dish['name'],
            'qty':quantity, 'station':station, 'duration_min':dish['prep_min']*ceil(quantity/batch),
            'status':'waiting', 'started_at':None, 'finished_at':None, 'delay_min':0}
    order = {'id':ident, 'table_id':None}
    course = {'course_no':1, 'fired_at':at.isoformat(), 'status':'fired'}
    return order, course, [task]


def minutes(value, at):
    return max(0, ceil((kitchen.parse(value)-at).total_seconds()/60)) if value else None


def menu_with_eta(conn, at=None, holder=None, count_holds=False):
    at = at or kitchen.clock()
    rows = kitchen.courses(conn)
    menu = engine.menu(conn, holder, count_holds)
    for dish in menu:
        eta = None
        if dish['available']:
            preview = kitchen.plan(conn, at, rows=rows+[hypothetical(dish, 1, -1, at)])
            eta = minutes(preview['tasks'][-1]['estimated_finish_at'], at)
        dish['estimated_wait_min'] = eta
        dish['eta_status'] = 'unavailable' if not dish['available'] else 'uncertain' if eta is None else 'estimated'
    return menu


def scenario(conn, request, at=None):
    """Run the same scheduler on copied tasks; only hypothetical workload is added."""
    at = at or kitchen.clock()
    rows = kitchen.courses(conn)
    baseline = kitchen.plan(conn, at, rows=rows)
    changed = deepcopy(rows)
    if request.delay_task_id:
        task = next((t for _,_,tasks in changed for t in tasks if t['id']==request.delay_task_id and t['status']=='preparing'), None)
        if task is None:
            raise engine.DomainError(409, {'error':'task_not_cooking'})
        task['delay_min'] += request.delay_min
    if request.new_orders:
        dish = engine.lookup(engine.menu(conn), request.menu_item_id)
        # A workload stress test, not a stock feasibility promise.
        changed.extend(hypothetical(dish, request.quantity, -i-1, at) for i in range(request.new_orders))
    pauses = {request.station:request.pause_min} if request.station else {}
    simulated = kitchen.plan(conn, at, rows=changed, station_pauses=pauses)
    before = {(c['order_id'],c['course_no']):c for c in baseline['courses']}
    comparisons = []
    for c in simulated['courses']:
        key = (c['order_id'], c['course_no'])
        old = minutes(before[key]['estimated_finish_at'],at) if key in before else None
        new = minutes(c['estimated_finish_at'],at)
        comparisons.append({'order_id':c['order_id'],'table_id':c['table_id'],'course_no':c['course_no'],
            'hypothetical':c['order_id']<0,'baseline_min':old,'scenario_min':new,
            'delta_min':new-old if new is not None and old is not None else None,
            'scenario_finish_gap_min':c['estimated_finish_gap_min']})
    return {'as_of':at.isoformat(), 'read_only':True, 'courses':comparisons,
            'baseline_tasks':len(baseline['tasks']), 'scenario_tasks':len(simulated['tasks']),
            'unknown_completions':sum(c['scenario_min'] is None for c in comparisons),
            'assumption':'New orders are hypothetical kitchen workload; stock is not reserved or checked. Station pause delays new work only.'}
