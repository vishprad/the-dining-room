"""Restaurant MVP API backed by SQLite; frontend contract unchanged."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from math import isfinite

from fastapi import FastAPI, HTTPException, Request, Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import db, engine, kitchen, copilot, security, forecasting
from .recommend import recommend as recommend_dishes

@asynccontextmanager
async def lifespan(app):
    db.initialize()
    yield

app = FastAPI(title="Restaurant MVP", version="0.2.0", lifespan=lifespan)
app.add_middleware(security.BodyLimit)
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"

@app.middleware('http')
async def access_control(request: Request, call_next):
    path = request.url.path.rstrip('/') or '/'
    method = request.method
    if not security.enabled() and not security.loopback_only(request):
        return JSONResponse({'error':'local_demo_only','detail':'Configure RESTAURANT_STAFF_PASSWORD before LAN access'},status_code=403)
    if path.startswith('/api/') and method not in ('GET','HEAD','OPTIONS') and not security.origin_allowed(request):
        return JSONResponse({'error':'cross_origin_request'},status_code=403)
    staff_login = False
    if security.enabled():
        if path.startswith('/api/'):
            import re
            public = (method=='GET' and path=='/api/menu') or (method=='PUT' and path=='/api/holds') or (method=='POST' and path in ('/api/recommend','/api/orders')) or (method=='GET' and re.fullmatch(r'/api/orders/\d+',path)) or (method=='POST' and re.fullmatch(r'/api/orders/\d+/courses/\d+/fire',path))
            if not public and not security.staff_session(request):
                return JSONResponse({'error':'staff_auth_required'},status_code=401)
        elif not (path.startswith(('/t/','/customer/','/shared/','/frontend/customer/','/frontend/shared/'))):
            if not security.staff_session(request):
                if not security.check_basic(request):
                    return JSONResponse({'error':'staff_auth_required'},status_code=401,headers={'WWW-Authenticate':'Basic realm="The Dining Room", charset="UTF-8"'})
                staff_login=True
    response = await call_next(request)
    if staff_login:
        security.set_cookie(response,request,security.STAFF_COOKIE,'staff')
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='same-origin'
    if path.startswith('/api/') or staff_login or path.startswith('/staff'):
        response.headers['Cache-Control']='no-store'
    return response


@app.exception_handler(engine.DomainError)
async def domain_error(request: Request, exc: engine.DomainError):
    return JSONResponse(status_code=exc.status, content=exc.payload)

# Bound IDs to SQLite's signed 64-bit integer domain.
SQLITE_MAX_ID = 2**63 - 1
BodyID = Annotated[int, Field(ge=1, le=SQLITE_MAX_ID)]
RouteID = Annotated[int, PathParam(ge=1, le=SQLITE_MAX_ID)]

def _safe_json(value):
    # Invalid JSON numbers can be echoed by Pydantic in validation errors.
    # Convert only non-finite floats, preserving the usual validation shape.
    if isinstance(value, float) and not isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _safe_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_json(v) for v in value]
    return value

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": _safe_json(jsonable_encoder(exc.errors()))})

# A cart's random id, made by the customer's browser (one per table per phone).
HolderID = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]

class RecommendRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    holder: HolderID | None = None

class CartItem(BaseModel):
    menu_item_id: BodyID
    qty: int = Field(gt=0, le=100)
    course_no: Annotated[int, Field(ge=1, le=3)]

class OrderRequest(BaseModel):
    table_id: BodyID
    idempotency_key: str = Field(min_length=1, max_length=128)
    items: list[CartItem] = Field(min_length=1, max_length=100)
    holder: HolderID | None = None

class HoldItem(BaseModel):
    menu_item_id: BodyID
    qty: int = Field(ge=0, le=100)

class HoldRequest(BaseModel):
    holder: HolderID
    table_id: BodyID
    items: list[HoldItem] = Field(max_length=100)

class CourseStatus(BaseModel):
    status: Literal["preparing", "ready", "served"]

class RestockRequest(BaseModel):
    qty: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)

class TableStatus(BaseModel):
    status: Literal["available", "occupied", "cleaning"]

class MenuToggle(BaseModel):
    manual_off: bool

class KitchenDelay(BaseModel):
    delay_min: int = Field(ge=1, le=120)

class ScenarioRequest(BaseModel):
    station: Literal['stove','tandoor','cold'] | None = None
    pause_min: int = Field(default=0, ge=0, le=120)
    delay_task_id: str | None = Field(default=None, max_length=64)
    delay_min: int = Field(default=0, ge=0, le=120)
    menu_item_id: BodyID | None = None
    new_orders: int = Field(default=0, ge=0, le=10)
    quantity: int = Field(default=1, ge=1, le=10)

def scoped_holder(request: Request, holder, table_id=None):
    # Protected LAN carts belong to a signed customer session, not a supplied ID.
    if not security.enabled():
        return holder
    owner = security.customer_session(request, table_id)
    return f"session:{owner}" if owner else None


@app.get("/api/menu")
def get_menu(request: Request, include_eta: bool=False, holder: HolderID | None = None):
    # A customer passes their cart id: stock in OTHER carts is shown as reserved.
    counted = holder is not None
    holder = scoped_holder(request, holder) if counted else None
    with db.transaction() as conn:
        return copilot.menu_with_eta(conn, holder=holder, count_holds=counted) if include_eta else engine.menu(conn, holder, counted)

@app.put("/api/holds")
def put_holds(request: HoldRequest, http_request: Request):
    holder = scoped_holder(http_request, request.holder, request.table_id)
    if not holder:
        raise HTTPException(403, 'Open the correct table menu first')
    with db.transaction(write=True) as conn:
        return engine.set_holds(conn, holder, request.table_id, [(i.menu_item_id, i.qty) for i in request.items])

@app.get('/api/copilot/forecast')
def inventory_forecast():
    with db.transaction() as conn: return copilot.forecast(conn)

@app.post('/api/copilot/scenario')
def simulate_scenario(request: ScenarioRequest):
    if request.new_orders and request.menu_item_id is None:
        raise HTTPException(422, 'Choose a dish for hypothetical orders')
    if (request.pause_min and not request.station) or (request.delay_min and not request.delay_task_id):
        raise HTTPException(422, 'Choose a station or cooking task for the delay')
    with db.transaction() as conn: return copilot.scenario(conn, request)

class HistoryImport(BaseModel):
    csv: str = Field(min_length=1, max_length=55000)


@app.get("/api/forecast")
def daily_forecast(mode: Literal["real", "demo"]="real", horizon: Annotated[int, Field(ge=1, le=7)]=3):
    with db.transaction() as conn:
        return forecasting.forecast(conn, mode, horizon)


@app.post("/api/forecast/history")
def load_forecast_history(request: HistoryImport):
    try:
        with db.transaction(write=True) as conn:
            return forecasting.import_history(conn, request.csv)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/recommend")
def recommend(request: RecommendRequest, http_request: Request):
    with db.transaction() as conn:
        return recommend_dishes(request.query, engine.menu(conn, scoped_holder(http_request, request.holder), count_holds=True))

@app.post("/api/orders", status_code=201)
def place_order(request: OrderRequest, http_request: Request):
    owner = None
    if security.enabled() and not security.staff_session(http_request):
        owner = security.customer_session(http_request,request.table_id)
        if not owner:
            raise HTTPException(403,'Open the correct table menu first')
    with db.transaction(write=True) as conn:
        order, created = engine.place(conn,request,customer_session=owner,holder=scoped_holder(http_request, request.holder, request.table_id))
    return JSONResponse(status_code=201 if created else 200,content=order)

@app.get("/api/orders")
def list_orders(active: bool=False):
    with db.transaction() as conn: return engine.list_orders(conn,active)

@app.get("/api/orders/{order_id}")
def get_order(order_id: RouteID, request: Request):
    with db.transaction() as conn:
        security.require_order_owner(request,conn,order_id)
        return engine.get_order(conn,order_id)

@app.post("/api/orders/{order_id}/accept")
def accept(order_id: RouteID):
    with db.transaction(write=True) as conn: return engine.action(conn,order_id,"accepted")

@app.post("/api/orders/{order_id}/reject")
def reject(order_id: RouteID):
    with db.transaction(write=True) as conn: return engine.action(conn,order_id,"rejected")

@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: RouteID):
    with db.transaction(write=True) as conn: return engine.action(conn,order_id,"cancelled")

@app.post("/api/orders/{order_id}/courses/{course_no}/fire")
def fire_course(order_id: RouteID,course_no: RouteID, request: Request):
    with db.transaction(write=True) as conn:
        security.require_order_owner(request,conn,order_id)
        order=engine.get_order(conn,order_id)
        return engine.fire(conn,order,engine.course_for(order,course_no))

@app.post("/api/orders/{order_id}/courses/{course_no}/status")
def change_course_status(order_id: RouteID,course_no: RouteID,request: CourseStatus):
    with db.transaction(write=True) as conn:
        return engine.set_course(conn,order_id,course_no,request.status)

@app.get("/api/kitchen/plan")
def kitchen_plan():
    with db.transaction() as conn: return kitchen.plan(conn)

@app.post("/api/kitchen/tasks/{task_id}/start")
def start_kitchen_task(task_id: str):
    with db.transaction(write=True) as conn: return kitchen.change_task(conn,task_id,"start")

@app.post("/api/kitchen/tasks/{task_id}/ready")
def ready_kitchen_task(task_id: str):
    with db.transaction(write=True) as conn: return kitchen.change_task(conn,task_id,"ready")

@app.post("/api/kitchen/tasks/{task_id}/delay")
def delay_kitchen_task(task_id: str, request: KitchenDelay):
    with db.transaction(write=True) as conn: return kitchen.change_task(conn,task_id,"delay",request.delay_min)

@app.get("/api/inventory")
def get_inventory():
    with db.transaction() as conn: return engine.inventory(conn)

@app.post("/api/inventory/{ingredient_id}/restock")
def restock(ingredient_id: RouteID,request: RestockRequest):
    with db.transaction(write=True) as conn: return engine.restock(conn,ingredient_id,request.qty)

@app.get("/api/alerts")
def get_alerts():
    with db.transaction() as conn: return engine.alerts(conn)

@app.get("/api/tables")
def get_tables():
    with db.transaction() as conn: return engine.tables(conn)

@app.get("/api/tables/{table_id}/bill")
def get_bill(table_id: RouteID):
    with db.transaction() as conn: return engine.table_bill(conn,table_id)

@app.post("/api/tables/{table_id}/pay")
def pay_bill(table_id: RouteID):
    with db.transaction(write=True) as conn: return engine.table_bill(conn,table_id,pay=True)

@app.post("/api/tables/{table_id}/status")
def change_table_status(table_id: RouteID,request: TableStatus):
    with db.transaction(write=True) as conn: return engine.set_table(conn,table_id,request.status)

@app.post("/api/menu/{menu_item_id}/toggle")
def toggle_menu(menu_item_id: RouteID,request: MenuToggle):
    with db.transaction(write=True) as conn: return engine.toggle(conn,menu_item_id,request.manual_off)

@app.post("/api/reset")
def reset():
    db.reset()
    return {"ok":True}

# These routes read the teammates' files at request time, so the backend starts
# even before frontend/customer and frontend/staff have been created.
def frontend_file(directory: str, relative_path: str = "index.html"):
    root = (FRONTEND / directory).resolve()
    if any(part.startswith(".") for part in relative_path.replace("\\", "/").split("/")):
        raise HTTPException(404, "Frontend file not available yet")
    path = (root / relative_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "Frontend file not available yet")
    return FileResponse(path)


@app.get("/t/{table_id:int}", include_in_schema=False)
@app.get("/t/{table_id:int}/", include_in_schema=False)
async def customer_page(table_id: BodyID, request: Request):
    response = frontend_file("customer")
    if security.enabled() and not security.customer_session(request,table_id):
        with db.transaction() as conn:
            if not conn.execute('SELECT 1 FROM tables WHERE id=?',(table_id,)).fetchone():
                raise HTTPException(404,'Table not found')
        security.set_cookie(response,request,security.CUSTOMER_COOKIE,f'{table_id}:{security.secrets.token_urlsafe(24)}')
        response.headers['Cache-Control']='no-store'
    return response


@app.get("/card/{table_id:int}", include_in_schema=False)
async def table_card(table_id: BodyID):
    with db.transaction() as conn:
        if not conn.execute('SELECT 1 FROM tables WHERE id=?', (table_id,)).fetchone():
            raise HTTPException(404, 'Table not found')
    return frontend_file("table-card")


@app.get("/staff", include_in_schema=False)
@app.get("/staff/", include_in_schema=False)
async def staff_page():
    return frontend_file("staff")


@app.get("/t/{table_id:int}/{asset:path}", include_in_schema=False)
async def table_asset(table_id: BodyID, asset: str):
    return frontend_file("customer", asset)


@app.get("/t/{asset:path}", include_in_schema=False)
@app.get("/customer/{asset:path}", include_in_schema=False)
async def customer_asset(asset: str):
    if asset.startswith("shared/"):
        return frontend_file("shared", asset.removeprefix("shared/"))
    return frontend_file("customer", asset)


@app.get("/staff/{asset:path}", include_in_schema=False)
async def staff_asset(asset: str):
    return frontend_file("staff", asset)


@app.get("/shared/{asset:path}", include_in_schema=False)
async def shared_asset(asset: str):
    return frontend_file("shared", asset)


@app.get("/frontend/{asset:path}", include_in_schema=False)
async def frontend_asset(asset: str):
    return frontend_file("", asset)


@app.get("/{asset:path}", include_in_schema=False)
async def staff_relative_asset(asset: str):
    # Relative URLs from /staff (without a trailing slash) resolve at the root.
    return frontend_file("staff", asset)


