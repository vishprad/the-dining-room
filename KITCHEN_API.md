# Live Kitchen Coordinator: frontend integration

The existing `/api/orders`, accept/fire/status, inventory, alert and table APIs remain available. The kitchen feature is additive and does not require changing the customer order payload. All data comes from the existing SQLite orders; no separate demo queue.

## Kitchen screen

Poll `GET /api/kitchen/plan` every 2 seconds, including immediately after any action. The response is:

```json
{
  "generated_at": "2026-01-01T12:00:00+00:00",
  "stations": [{"id":"stove","name":"Stove","capacity":1,"occupied":0}],
  "tasks": [{
    "id":"1-0","order_id":1,"table_id":1,"course_no":1,
    "menu_item_id":2,"name":"Paneer Butter Masala","qty":1,
    "station":"stove","duration_min":15,"status":"waiting",
    "action":"start_now","can_start":true,"delay_min":0,
    "started_at":null,"finished_at":null,
    "suggested_start_at":"2026-01-01T12:00:00+00:00",
    "estimated_finish_at":"2026-01-01T12:15:00+00:00","start_in_min":0
  }],
  "courses": [{"order_id":1,"table_id":1,"course_no":1,
    "estimated_finish_gap_min":0,"estimated_finish_at":"2026-01-01T12:15:00+00:00"}]
}
```

These are example values; render the actual response. IDs are strings, not numeric task IDs. Group tasks by station, then sort by `suggested_start_at` (preparing tasks first). Use `action` for the badge:

| Action | Display |
|---|---|
| `start_now` | Suggested start now |
| `waiting` | Start in N min |
| `preparing` | Cooking |
| `overdue` | Overdue; finish time uncertain |
| `blocked` | Waiting for an uncertain station |
| `ready` | Dish ready, waiting for other dishes in this course |

Use `can_start` to enable Start. A waiting dish can be started early when its station is physically free. Use `status` to determine which actions are legal. Null times mean unknown/not applicable, not zero. When all tasks are ready, their course transitions automatically to `ready` and leaves the active plan; use the existing orders API to display ready courses and mark those courses served.

## Controls

| Endpoint | Body | Result |
|---|---|---|
| `POST /api/kitchen/tasks/{id}/start` | none | refreshed plan |
| `POST /api/kitchen/tasks/{id}/ready` | none | refreshed plan |
| `POST /api/kitchen/tasks/{id}/delay` | `{"delay_min":5}` | refreshed plan |

Only preparing tasks accept ready or delay. Delay adds to the previous estimate, and does not restart the task. Station-busy responses are HTTP 409 (`error: station_busy`); refresh and tell staff why. Duplicate task mutations do not duplicate stock deduction. A stale task may return 404 after a course is completed/cancelled.

For task-managed courses, **do not use the old course-level preparing or ready controls**; the task controls update course status automatically. Use `POST /api/orders/{id}/courses/{n}/status` with `{"status":"served"}` when the entire course is ready. Legacy course-level preparing/ready still work when all dishes can occupy distinct free stations; otherwise use task actions.

## Customer screen

Keep the existing course release endpoint. Held courses do not appear in the kitchen plan. Accepted orders automatically fire their first course. Existing order objects now may include `kitchen_tasks` within each fired course; this is additive. The frontend can ignore that field or use it for dish progress. Estimated course completion may be displayed from the kitchen plan, never as a guaranteed arrival time.

## Quick live demonstration

1. Order one Paneer Butter Masala and two Butter Rotis in the same course; accept the order.
2. Both stations free: start curry immediately and roti in 11 minutes. Both are predicted to finish together. Compared with starting both immediately, estimated finish gap is 0 minutes instead of 11 (controlled example).
3. Start curry, report +5 minutes delay. Roti now targets approximately 16 minutes from curry start (adjusted for elapsed time).
4. Add a second table's Dal Tadka (stove). It waits behind the curry.
5. Try starting Dal while curry prepares; server rejects it. Mark curry ready, then the stove becomes free and the plan updates.

## Implementation assumptions and limits

- Deterministic release-order scheduling, station capacity one, single primary station per dish. This is not a trained model or a global optimizer.
- Estimated prep is per serving, except roti uses batches of up to two. Each line item remains one task. Cart limit: 100 lines, each quantity at most 100.
- Waiting tasks may move after each update; actual starts and finishes are fixed. Overdue tasks remain occupying stations. Staff cancellation removes tasks from the plan and must mean actual work is stopped/cleared.
- This prototype is for a trusted local demonstration. Existing API has no staff authentication, wildcard CORS, and a reset endpoint; do not expose it as a production restaurant service.
