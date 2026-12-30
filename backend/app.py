"""Restaurant MVP API backed by SQLite; frontend contract unchanged."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from math import isfinite

from fastapi import FastAPI, HTTPException, Request, Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import db, engine, kitchen
from .recommend import recommend as recommend_dishes

@asynccontextmanager
async def lifespan(app):
    db.initialize()
    yield

app = FastAPI(title="Restaurant MVP", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"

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

class RecommendRequest(BaseModel):
    query: str

class CartItem(BaseModel):
    menu_item_id: BodyID
    qty: int = Field(gt=0, le=100)
    course_no: BodyID

class OrderRequest(BaseModel):
    table_id: BodyID
    idempotency_key: str = Field(min_length=1)
    items: list[CartItem] = Field(min_length=1, max_length=100)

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

@app.get("/api/menu")
def get_menu():
    with db.transaction() as conn: return engine.menu(conn)

@app.post("/api/recommend")
def recommend(request: RecommendRequest):
    with db.transaction() as conn:
        return recommend_dishes(request.query, engine.menu(conn))

@app.post("/api/orders", status_code=201)
def place_order(request: OrderRequest):
    with db.transaction(write=True) as conn:
        order, created = engine.place(conn,request)
    return JSONResponse(status_code=201 if created else 200,content=order)

@app.get("/api/orders")
def list_orders(active: bool=False):
    with db.transaction() as conn: return engine.list_orders(conn,active)

@app.get("/api/orders/{order_id}")
def get_order(order_id: RouteID):
    with db.transaction() as conn: return engine.get_order(conn,order_id)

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
def fire_course(order_id: RouteID,course_no: RouteID):
    with db.transaction(write=True) as conn:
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
    path = (root / relative_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "Frontend file not available yet")
    return FileResponse(path)


@app.get("/t/{table_id:int}", include_in_schema=False)
@app.get("/t/{table_id:int}/", include_in_schema=False)
async def customer_page(table_id: BodyID):
    return frontend_file("customer")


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


