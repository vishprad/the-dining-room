"""SQLite persistence for the shared Restaurant MVP contract."""
import json
import os
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("RESTAURANT_DB_PATH", BASE / "restaurant.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS ingredients (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL,
 qty REAL NOT NULL CHECK(qty >= 0), threshold REAL NOT NULL CHECK(threshold >= 0)
);
CREATE TABLE IF NOT EXISTS menu (
 id INTEGER PRIMARY KEY, data TEXT NOT NULL, manual_off INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS recipes (
 menu_id INTEGER REFERENCES menu(id), ingredient_id INTEGER REFERENCES ingredients(id),
 qty REAL NOT NULL CHECK(qty > 0), PRIMARY KEY(menu_id, ingredient_id)
);
CREATE TABLE IF NOT EXISTS tables (
 id INTEGER PRIMARY KEY, label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'available'
);
CREATE TABLE IF NOT EXISTS orders (
 id INTEGER PRIMARY KEY, table_id INTEGER NOT NULL REFERENCES tables(id),
 idempotency_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
 created_at TEXT NOT NULL, data TEXT NOT NULL, customer_session TEXT
);
CREATE TABLE IF NOT EXISTS demand_history (
 day TEXT NOT NULL, menu_id INTEGER REFERENCES menu(id), qty INTEGER NOT NULL CHECK(qty>=0),
 PRIMARY KEY(day, menu_id)
);
-- Cart holds: dishes in a customer's cart, kept for them for a few minutes.
-- Stored per dish; stock maths turns them into ingredient amounts (see engine.held_ingredients).
CREATE TABLE IF NOT EXISTS cart_holds (
 holder TEXT NOT NULL, table_id INTEGER NOT NULL REFERENCES tables(id),
 menu_item_id INTEGER NOT NULL REFERENCES menu(id), qty INTEGER NOT NULL CHECK(qty > 0),
 expires_at REAL NOT NULL, PRIMARY KEY(holder, menu_item_id)
);
CREATE TABLE IF NOT EXISTS reservations (
 order_id INTEGER REFERENCES orders(id), course_no INTEGER NOT NULL,
 ingredient_id INTEGER REFERENCES ingredients(id), qty REAL NOT NULL CHECK(qty > 0),
 PRIMARY KEY(order_id, course_no, ingredient_id)
);
"""

@contextmanager
def transaction(write=False):
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    try:
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

def seed(conn):
    data = json.loads((BASE / "seed.json").read_text(encoding="utf-8"))
    conn.executemany("INSERT INTO ingredients VALUES (:id,:name,:unit,:qty,:threshold)", data["ingredients"])
    for dish in data["menu"]:
        recipe = dish["recipe"]
        item = {k:v for k,v in dish.items() if k != "recipe"}
        conn.execute("INSERT INTO menu(id,data) VALUES (?,?)", (item["id"], json.dumps(item)))
        conn.executemany("INSERT INTO recipes VALUES (?,?,?)",
                         [(item["id"], int(i), qty) for i,qty in recipe.items()])
    conn.executemany("INSERT INTO tables(id,label) VALUES (:id,:label)", data["tables"])

def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        if "customer_session" not in {row[1] for row in conn.execute("PRAGMA table_info(orders)")}:
            conn.execute("ALTER TABLE orders ADD COLUMN customer_session TEXT")
    with transaction(write=True) as conn:
        if not conn.execute("SELECT 1 FROM menu LIMIT 1").fetchone():
            seed(conn)

def reset():
    with transaction(write=True) as conn:
        for table in ("demand_history", "cart_holds", "reservations", "orders", "recipes", "menu", "ingredients", "tables"):
            conn.execute(f"DELETE FROM {table}")
        seed(conn)
