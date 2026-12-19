"""SQLite database connection, lean 7-table schema, and static domain catalogs."""

import json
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


# ---------------------------------------------------------------------------
# Static Domain Catalogs (no SQL tables needed for fixed config)
# ---------------------------------------------------------------------------

VILLAGES = [
    {"id": idx + 1, "name": name, "tehsil": tehsil, "distance_km": dist, "estimated_farmers": farmers}
    for idx, (name, tehsil, dist, farmers) in enumerate([
        ("Sanwer", "Sanwer", 28, 45),
        ("Depalpur", "Depalpur", 42, 42),
        ("Hatod", "Hatod", 18, 38),
        ("Rau", "Indore", 12, 34),
        ("Mhow", "Mhow", 23, 36),
        ("Kampel", "Indore", 22, 40),
        ("Betma", "Depalpur", 30, 35),
        ("Simrol", "Mhow", 21, 32),
        ("Khudel", "Indore", 16, 30),
        ("Mangliya", "Indore", 15, 29),
        ("Kanadiya", "Indore", 11, 28),
        ("Bicholi Hapsi", "Indore", 10, 26),
        ("Palda", "Indore", 9, 25),
        ("Lasudia", "Indore", 10, 28),
        ("Kshipra", "Sanwer", 31, 34),
        ("Dakachiya", "Sanwer", 26, 31),
        ("Gautampura", "Depalpur", 48, 37),
        ("Rangwasa", "Indore", 13, 30),
        ("Pigdambar", "Mhow", 14, 27),
        ("Bijalpur", "Indore", 9, 24),
        ("Barlai", "Sanwer", 34, 33),
        ("Chandrawatiganj", "Sanwer", 37, 30),
        ("Dharnawad", "Sanwer", 29, 28),
        ("Pedmi", "Indore", 24, 31),
        ("Tillor Khurd", "Indore", 20, 29),
        ("Tillor Buzurg", "Indore", 22, 30),
        ("Asrawad Khurd", "Indore", 14, 26),
        ("Limbodi", "Indore", 8, 22),
        ("Morod", "Indore", 15, 28),
        ("Machal", "Indore", 17, 29),
        ("Hatuniya", "Depalpur", 36, 32),
        ("Jamli", "Mhow", 27, 28),
        ("Kevadiya", "Depalpur", 39, 27),
        ("Solsinda", "Sanwer", 33, 31),
        ("Kelod Kartal", "Indore", 13, 25),
        ("Kishanganj", "Mhow", 25, 30),
        ("Manpur", "Mhow", 44, 28),
        ("Jaitpura", "Sanwer", 30, 26),
        ("Panod", "Indore", 23, 25),
        ("Bavliya Khurd", "Indore", 19, 24),
    ])
]
VILLAGES_BY_ID = {v["id"]: v for v in VILLAGES}
VILLAGES_BY_NAME = {v["name"]: v for v in VILLAGES}


SERVICE_TYPES = [
    {
        "id": 1,
        "code": "tractor_rotavator",
        "name_en": "Tractor + Rotavator",
        "name_hi": "ट्रैक्टर + रोटावेटर",
        "description_en": "Breaks up soil with rotavator, includes tractor, operator and diesel to prepare field for sowing.",
        "pricing_unit": "hour",
        "rate": 1000,
        "deposit_amount": 0,
        "requires_operator": 1,
        "requires_tractor": 0,
        "default_hours_per_unit": 1.0,
        "primary_category": "tractor",
    },
    {
        "id": 2,
        "code": "seed_drill",
        "name_en": "Seed Drill",
        "name_hi": "सीड ड्रिल",
        "description_en": "Sows soybean or wheat in straight rows at the right depth, pulled by our tractor with an operator.",
        "pricing_unit": "acre",
        "rate": 900,
        "deposit_amount": 0,
        "requires_operator": 1,
        "requires_tractor": 1,
        "default_hours_per_unit": 0.75,
        "primary_category": "seed_drill",
    },
    {
        "id": 3,
        "code": "combine_harvester",
        "name_en": "Combine Harvester",
        "name_hi": "कंबाइन हार्वेस्टर",
        "description_en": "Cuts, threshes and cleans soybean or wheat crop in one pass, with a trained operator.",
        "pricing_unit": "acre",
        "rate": 2000,
        "deposit_amount": 0,
        "requires_operator": 1,
        "requires_tractor": 0,
        "default_hours_per_unit": 0.6,
        "primary_category": "combine_harvester",
    },
    {
        "id": 4,
        "code": "small_tools",
        "name_en": "Small Tools",
        "name_hi": "छोटे उपकरण (स्प्रेयर / पंप)",
        "description_en": "Battery sprayers and water pumps taken home against a refundable security deposit.",
        "pricing_unit": "day",
        "rate": 300,
        "deposit_amount": 500,
        "requires_operator": 0,
        "requires_tractor": 0,
        "default_hours_per_unit": 14.0,
        "primary_category": "battery_sprayer",
    },
    {
        "id": 5,
        "code": "straw_reaper",
        "name_en": "Straw Reaper",
        "name_hi": "स्ट्रॉ रीपर (भूसा मशीन)",
        "description_en": "Collects wheat straw and makes clean bhusa after harvest, pulled by our tractor with operator.",
        "pricing_unit": "acre",
        "rate": 700,
        "deposit_amount": 0,
        "requires_operator": 1,
        "requires_tractor": 1,
        "default_hours_per_unit": 0.5,
        "primary_category": "straw_reaper",
    },
]
SERVICE_TYPES_BY_CODE = {s["code"]: s for s in SERVICE_TYPES}


# ---------------------------------------------------------------------------
# Lean 7-Table Schema
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
-- 1. Customers, Admin & Owner
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE,
    phone TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('customer', 'admin', 'owner')),
    village_id INTEGER,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 2. Machines & Tools
CREATE TABLE IF NOT EXISTS machines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid INTEGER NOT NULL UNIQUE,
    unit_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN (
        'tractor', 'seed_drill', 'combine_harvester',
        'straw_reaper', 'battery_sprayer', 'water_pump'
    )),
    brand_model TEXT NOT NULL DEFAULT '',
    deposit_amount REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'maintenance', 'retired')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 3. Operators / Workers
CREATE TABLE IF NOT EXISTS operators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    skills TEXT NOT NULL,
    shift_start TEXT NOT NULL DEFAULT '06:00',
    shift_end TEXT NOT NULL DEFAULT '20:00',
    daily_wage REAL NOT NULL DEFAULT 600,
    village_id INTEGER,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'on_leave', 'inactive')),
    notes TEXT NOT NULL DEFAULT ''
);

-- 4. Bookings
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_code TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    farmer_name TEXT NOT NULL,
    farmer_phone TEXT NOT NULL,
<<<<<<< HEAD
    village_id INTEGER NOT NULL REFERENCES villages(id),
=======
    farmer_email TEXT NOT NULL DEFAULT '',
    village_id INTEGER NOT NULL,
>>>>>>> 4133cb0 (feat: change in the ui and features)
    crop TEXT NOT NULL,
    land_acres REAL NOT NULL DEFAULT 1.0,
    service_code TEXT NOT NULL,
    machine_id INTEGER NOT NULL REFERENCES machines(id),
    coupled_tractor_id INTEGER REFERENCES machines(id),
    operator_id INTEGER REFERENCES operators(id),
    booking_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    quantity REAL NOT NULL,
    deposit_amount REAL NOT NULL DEFAULT 0,
    total_amount REAL NOT NULL,
    payment_method TEXT NOT NULL CHECK (payment_method IN ('UPI', 'COD')),
    status TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'in_progress', 'completed', 'cancelled')),
    field_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 5. Payments
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    amount REAL NOT NULL CHECK (amount > 0),
    method TEXT NOT NULL CHECK (method IN ('UPI', 'COD')),
    reference TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    recorded_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 6. Notifications (SMS + Email unified)
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER REFERENCES bookings(id) ON DELETE SET NULL,
    recipient_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    channel TEXT NOT NULL CHECK (channel IN ('SMS', 'EMAIL')),
    recipient TEXT NOT NULL,
    recipient_name TEXT NOT NULL,
    message_type TEXT NOT NULL CHECK (message_type IN (
        'booking_confirmation', 'payment_reminder', 'payment_receipt', 'status_update'
    )),
    subject TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    gateway TEXT NOT NULL DEFAULT 'simulator',
    status TEXT NOT NULL DEFAULT 'sent',
    provider_ref TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 7. Running Expenses
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id INTEGER REFERENCES machines(id),
    expense_date TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN (
        'diesel', 'repair', 'maintenance', 'operator_wage', 'oil_filter', 'transport', 'other'
    )),
    amount REAL NOT NULL CHECK (amount >= 0),
    description TEXT NOT NULL DEFAULT '',
    recorded_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

<<<<<<< HEAD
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
=======
-- 8. Schedule Configuration (Working Days, Working Hours, Slots, Blocked Dates)
CREATE TABLE IF NOT EXISTS schedule_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
>>>>>>> 4133cb0 (feat: change in the ui and features)
);

CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(booking_date, end_date);
CREATE INDEX IF NOT EXISTS idx_bookings_machine ON bookings(machine_id, booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_tractor ON bookings(coupled_tractor_id, booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_operator ON bookings(operator_id, booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_customer ON bookings(customer_id);
CREATE INDEX IF NOT EXISTS idx_bookings_village ON bookings(village_id);
CREATE INDEX IF NOT EXISTS idx_bookings_status ON bookings(status);
CREATE INDEX IF NOT EXISTS idx_payments_booking ON payments(booking_id);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(expense_date);
CREATE INDEX IF NOT EXISTS idx_expenses_machine ON expenses(machine_id);
CREATE INDEX IF NOT EXISTS idx_notif_booking ON notifications(booking_id);
CREATE INDEX IF NOT EXISTS idx_notif_recipient ON notifications(recipient_user_id, channel);
"""


<<<<<<< HEAD
=======
def default_schedule_config() -> dict:
    slots = []
    for h in range(6, 20):
        for m in ("00", "30"):
            slots.append({"time": f"{h:02d}:{m}", "enabled": True})
    return {
        "working_days": {str(i): True for i in range(7)},  # 0=Mon .. 6=Sun
        "working_hours": {"start": "06:00", "end": "20:00"},
        "time_slots": slots,
        "blocked_dates": [],
    }


def get_schedule_config(conn: sqlite3.Connection) -> dict:
    cfg = default_schedule_config()
    try:
        rows = conn.execute("SELECT key, value FROM schedule_config").fetchall()
    except sqlite3.OperationalError:
        return cfg
    for r in rows:
        try:
            cfg[r["key"]] = json.loads(r["value"])
        except (ValueError, TypeError):
            pass
    return cfg


def save_schedule_config(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute(
        """
        INSERT INTO schedule_config (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, json.dumps(value)),
    )


CATEGORY_PREFIX = {
    "tractor": "TR",
    "seed_drill": "SD",
    "combine_harvester": "CH",
    "straw_reaper": "SR",
    "battery_sprayer": "BS",
    "water_pump": "WP",
}

CATEGORY_SERVICE_CODE = {
    "tractor": "tractor_rotavator",
    "seed_drill": "seed_drill",
    "combine_harvester": "combine_harvester",
    "straw_reaper": "straw_reaper",
    "battery_sprayer": "small_tools",
    "water_pump": "small_tools",
}


def next_machine_ids(conn: sqlite3.Connection, category: str) -> tuple[int, str]:
    """Return (next_uid, next_category_unit_code) e.g. (30, 'TR-09')."""
    max_uid = conn.execute("SELECT COALESCE(MAX(uid), 0) FROM machines").fetchone()[0]
    prefix = CATEGORY_PREFIX.get(category, "MC")
    rows = conn.execute("SELECT unit_code FROM machines WHERE category = ?", (category,)).fetchall()
    max_num = 0
    for r in rows:
        parts = str(r["unit_code"]).split("-")
        if len(parts) == 2 and parts[1].isdigit():
            max_num = max(max_num, int(parts[1]))
    return int(max_uid) + 1, f"{prefix}-{max_num + 1:02d}"


>>>>>>> 4133cb0 (feat: change in the ui and features)
def init_db() -> None:
    conn = get_connection()
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()
