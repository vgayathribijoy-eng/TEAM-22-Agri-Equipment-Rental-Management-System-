"""SQLite database connection and relational schema for Dharti Agri Rentals."""

import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
DEFAULT_DB_PATH = INSTANCE_DIR / "dharti_agri.db"


def get_db_path() -> Path:
    custom = os.environ.get("DHARTI_DB_PATH")
    if custom:
        return Path(custom)
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS villages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    tehsil TEXT NOT NULL DEFAULT 'Indore',
    distance_km REAL NOT NULL DEFAULT 10,
    estimated_farmers INTEGER NOT NULL DEFAULT 30
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE,
    phone TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('customer', 'worker', 'admin', 'owner')),
    village_id INTEGER REFERENCES villages(id),
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS service_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name_en TEXT NOT NULL,
    name_hi TEXT NOT NULL,
    description_en TEXT NOT NULL,
    pricing_unit TEXT NOT NULL CHECK (pricing_unit IN ('hour', 'acre', 'day')),
    rate REAL NOT NULL,
    deposit_amount REAL NOT NULL DEFAULT 0,
    requires_operator INTEGER NOT NULL DEFAULT 1,
    requires_tractor INTEGER NOT NULL DEFAULT 0,
    default_hours_per_unit REAL NOT NULL DEFAULT 1.0,
    primary_category TEXT NOT NULL,
    is_primary INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS machines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    brand_model TEXT NOT NULL DEFAULT '',
    deposit_amount REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'maintenance', 'retired')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS operators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    skills TEXT NOT NULL,
    shift_start TEXT NOT NULL DEFAULT '06:00',
    shift_end TEXT NOT NULL DEFAULT '20:00',
    daily_wage REAL NOT NULL DEFAULT 600,
    village_id INTEGER REFERENCES villages(id),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'on_leave', 'inactive')),
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_code TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    farmer_name TEXT NOT NULL,
    farmer_phone TEXT NOT NULL,
    village_id INTEGER NOT NULL REFERENCES villages(id),
    crop TEXT NOT NULL,
    season TEXT NOT NULL DEFAULT 'Rabi (Wheat)',
    land_acres REAL NOT NULL DEFAULT 1.0,
    service_type_id INTEGER NOT NULL REFERENCES service_types(id),
    machine_id INTEGER NOT NULL REFERENCES machines(id),
    coupled_tractor_id INTEGER REFERENCES machines(id),
    operator_id INTEGER REFERENCES operators(id),
    booking_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    duration_hours REAL NOT NULL DEFAULT 1.0,
    billing_unit TEXT NOT NULL CHECK (billing_unit IN ('hour', 'acre', 'day')),
    quantity REAL NOT NULL,
    hours_logged REAL NOT NULL DEFAULT 0,
    acres_logged REAL NOT NULL DEFAULT 0,
    days_logged REAL NOT NULL DEFAULT 0,
    rate REAL NOT NULL,
    subtotal REAL NOT NULL,
    deposit_amount REAL NOT NULL DEFAULT 0,
    total_amount REAL NOT NULL,
    payment_method TEXT NOT NULL CHECK (payment_method IN ('UPI', 'COD')),
    payment_status TEXT NOT NULL DEFAULT 'unpaid' CHECK (payment_status IN ('unpaid', 'partial', 'paid')),
    paid_amount REAL NOT NULL DEFAULT 0,
    upi_ref TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'in_progress', 'completed', 'cancelled')),
    field_notes TEXT NOT NULL DEFAULT '',
    sms_sent_at TEXT,
    reminder_count INTEGER NOT NULL DEFAULT 0,
    last_reminder_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    amount REAL NOT NULL CHECK (amount > 0),
    method TEXT NOT NULL CHECK (method IN ('UPI', 'COD')),
    reference TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    recorded_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id INTEGER REFERENCES machines(id),
    expense_date TEXT NOT NULL,
    season TEXT NOT NULL DEFAULT 'Rabi (Wheat)',
    category TEXT NOT NULL CHECK (category IN (
        'diesel', 'repair', 'maintenance', 'operator_wage', 'oil_filter', 'transport', 'other'
    )),
    amount REAL NOT NULL CHECK (amount >= 0),
    description TEXT NOT NULL DEFAULT '',
    recorded_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS sms_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER REFERENCES bookings(id) ON DELETE SET NULL,
    recipient_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    recipient_phone TEXT NOT NULL,
    recipient_name TEXT NOT NULL,
    message_type TEXT NOT NULL CHECK (message_type IN (
        'booking_confirmation', 'payment_reminder', 'payment_receipt', 'status_update'
    )),
    message_hindi TEXT NOT NULL,
    gateway TEXT NOT NULL DEFAULT 'simulator',
    status TEXT NOT NULL DEFAULT 'sent' CHECK (status IN ('sent', 'queued', 'failed')),
    provider_ref TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS worker_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    worker_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    booking_id INTEGER REFERENCES bookings(id) ON DELETE SET NULL,
    job_title TEXT NOT NULL DEFAULT '',
    work_date TEXT NOT NULL,
    hours_per_day REAL NOT NULL CHECK (hours_per_day > 0),
    duration_days INTEGER NOT NULL DEFAULT 1 CHECK (duration_days >= 1),
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'joined' CHECK (status IN ('joined', 'approved', 'completed', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS shop_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'supplies',
    unit TEXT NOT NULL DEFAULT 'piece',
    price REAL NOT NULL CHECK (price >= 0),
    stock INTEGER NOT NULL DEFAULT 50,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS shop_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_code TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES shop_items(id),
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    unit_price REAL NOT NULL,
    total_amount REAL NOT NULL,
    payment_method TEXT NOT NULL DEFAULT 'COD' CHECK (payment_method IN ('UPI', 'COD')),
    status TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'delivered', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(booking_date, end_date);
CREATE INDEX IF NOT EXISTS idx_bookings_machine ON bookings(machine_id, booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_tractor ON bookings(coupled_tractor_id, booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_operator ON bookings(operator_id, booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_customer ON bookings(customer_id);
CREATE INDEX IF NOT EXISTS idx_bookings_village ON bookings(village_id);
CREATE INDEX IF NOT EXISTS idx_bookings_status ON bookings(status, payment_status);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(expense_date);
CREATE INDEX IF NOT EXISTS idx_expenses_machine ON expenses(machine_id);
CREATE INDEX IF NOT EXISTS idx_sms_booking ON sms_messages(booking_id);
CREATE INDEX IF NOT EXISTS idx_sms_recipient ON sms_messages(recipient_user_id);
"""


def _migrate_constraints(conn: sqlite3.Connection) -> None:
    """Upgrade legacy CHECK constraints on users (add worker) and machines (custom categories)."""
    users_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
    ).fetchone()
    if users_sql and "'worker'" not in (users_sql["sql"] or ""):
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("""
            BEGIN;
            CREATE TABLE users_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE,
                phone TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('customer', 'worker', 'admin', 'owner')),
                village_id INTEGER REFERENCES villages(id),
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            INSERT INTO users_new (id, username, phone, name, role, village_id, password_hash, created_at)
            SELECT id, username, phone, name, role, village_id, password_hash, created_at FROM users;
            DROP TABLE users;
            ALTER TABLE users_new RENAME TO users;
            COMMIT;
        """)
        conn.execute("PRAGMA foreign_keys = ON")

    user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "email" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN email TEXT NOT NULL DEFAULT ''")

    machines_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='machines'"
    ).fetchone()
    if machines_sql and "CHECK (category IN" in (machines_sql["sql"] or ""):
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("""
            BEGIN;
            CREATE TABLE machines_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                unit_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                brand_model TEXT NOT NULL DEFAULT '',
                deposit_amount REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'maintenance', 'retired')),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            INSERT INTO machines_new (id, unit_code, name, category, brand_model, deposit_amount, status, notes, created_at)
            SELECT id, unit_code, name, category, brand_model, deposit_amount, status, notes, created_at FROM machines;
            DROP TABLE machines;
            ALTER TABLE machines_new RENAME TO machines;
            COMMIT;
        """)
        conn.execute("PRAGMA foreign_keys = ON")


def init_db() -> None:
    conn = get_connection()
    try:
        conn.executescript(SCHEMA_SQL)
        _migrate_constraints(conn)
        conn.commit()
    finally:
        conn.close()
