"""SQLite database connection, relational schema, and safe migrations for Dharti Agri Rentals."""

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
    role TEXT NOT NULL CHECK (role IN ('customer', 'worker', 'executive', 'admin', 'owner')),
    village_id INTEGER REFERENCES villages(id),
    address TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT '',
    panchayat TEXT NOT NULL DEFAULT '',
    pin_code TEXT NOT NULL DEFAULT '',
    preferred_language TEXT NOT NULL DEFAULT 'Hindi',
    sms_consent INTEGER NOT NULL DEFAULT 0,
    whatsapp_consent INTEGER NOT NULL DEFAULT 0,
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
    rental_price REAL NOT NULL DEFAULT 0,
    assigned_operator_id INTEGER,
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
    address TEXT NOT NULL DEFAULT '',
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
    address TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT '',
    panchayat TEXT NOT NULL DEFAULT '',
    pin_code TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'web',
    call_id INTEGER,
    sms_consent INTEGER NOT NULL DEFAULT 0,
    whatsapp_consent INTEGER NOT NULL DEFAULT 0,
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
    source_language TEXT NOT NULL DEFAULT 'English/Hindi',
    target_language TEXT NOT NULL DEFAULT 'Hindi',
    gateway TEXT NOT NULL DEFAULT 'simulator',
    status TEXT NOT NULL DEFAULT 'sent' CHECK (status IN (
        'sent', 'queued', 'delivered', 'undelivered', 'failed', 'not_sent'
    )),
    provider_ref TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT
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

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_sid TEXT UNIQUE,
    direction TEXT NOT NULL DEFAULT 'inbound' CHECK (direction IN ('inbound', 'outbound')),
    farmer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    caller_phone TEXT NOT NULL,
    caller_name TEXT NOT NULL DEFAULT 'Unknown Farmer',
    to_number TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ringing' CHECK (status IN (
        'ringing', 'in_progress', 'completed', 'missed', 'rejected',
        'no_answer', 'busy', 'failed', 'callback_requested'
    )),
    source TEXT NOT NULL DEFAULT 'twilio' CHECK (source IN ('twilio', 'demo')),
    is_simulated INTEGER NOT NULL DEFAULT 0,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    booking_id INTEGER REFERENCES bookings(id) ON DELETE SET NULL,
    handled_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    notes TEXT NOT NULL DEFAULT '',
    answered_at TEXT,
    ended_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    farmer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    phone TEXT NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('sms', 'whatsapp')),
    message_hindi TEXT NOT NULL,
    template_name TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT 'none',
    provider_message_id TEXT NOT NULL DEFAULT '',
    submission_status TEXT NOT NULL DEFAULT 'pending' CHECK (submission_status IN (
        'pending', 'submitted', 'failed', 'not_sent', 'skipped_no_consent'
    )),
    delivery_status TEXT NOT NULL DEFAULT 'not_sent' CHECK (delivery_status IN (
        'not_sent', 'queued', 'sent', 'delivered', 'read', 'failed', 'undelivered', 'skipped_no_consent'
    )),
    error_details TEXT NOT NULL DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE(booking_id, channel)
);

CREATE TABLE IF NOT EXISTS time_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id INTEGER REFERENCES machines(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    is_enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS blocked_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id INTEGER REFERENCES machines(id) ON DELETE CASCADE,
    block_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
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
CREATE INDEX IF NOT EXISTS idx_calls_status ON calls(status);
CREATE INDEX IF NOT EXISTS idx_calls_phone ON calls(caller_phone);
CREATE INDEX IF NOT EXISTS idx_calls_created ON calls(created_at);
CREATE INDEX IF NOT EXISTS idx_notifications_booking ON notifications(booking_id);
CREATE INDEX IF NOT EXISTS idx_notifications_provider_id ON notifications(provider_message_id);
"""


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def _table_sql(conn: sqlite3.Connection, table_name: str) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
    ).fetchone()
    return row["sql"] if row and row["sql"] else ""


def _add_missing_columns(conn: sqlite3.Connection, table_name: str, columns: list[tuple[str, str]]) -> None:
    existing = _table_columns(conn, table_name)
    for col_name, col_def in columns:
        if col_name not in existing:
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")


def _migrate_constraints(conn: sqlite3.Connection) -> None:
    """Safely upgrade legacy CHECK constraints & add Call Center columns without deleting rows."""
    users_sql = _table_sql(conn, "users")
    if "'worker'" not in users_sql or "'executive'" not in users_sql:
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("BEGIN")
            conn.execute("""
                CREATE TABLE users_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE,
                    phone TEXT NOT NULL UNIQUE,
                    email TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('customer', 'worker', 'executive', 'admin', 'owner')),
                    village_id INTEGER REFERENCES villages(id),
                    address TEXT NOT NULL DEFAULT '',
                    district TEXT NOT NULL DEFAULT '',
                    panchayat TEXT NOT NULL DEFAULT '',
                    pin_code TEXT NOT NULL DEFAULT '',
                    preferred_language TEXT NOT NULL DEFAULT 'Hindi',
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
            """)
            existing_cols = _table_columns(conn, "users")
            col = lambda name, default: name if name in existing_cols else f"{default} AS {name}"
            conn.execute(f"""
                INSERT INTO users_new (
                    id, username, phone, email, name, role, village_id,
                    address, district, panchayat, pin_code, preferred_language,
                    password_hash, created_at
                )
                SELECT
                    id, username, phone,
                    {col('email', "''")},
                    name, role, village_id,
                    {col('address', "''")},
                    {col('district', "''")},
                    {col('panchayat', "''")},
                    {col('pin_code', "''")},
                    {col('preferred_language', "'Hindi'")},
                    password_hash, created_at
                FROM users
            """)
            conn.execute("DROP TABLE users")
            conn.execute("ALTER TABLE users_new RENAME TO users")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    _add_missing_columns(conn, "users", [
        ("email", "TEXT NOT NULL DEFAULT ''"),
        ("address", "TEXT NOT NULL DEFAULT ''"),
        ("district", "TEXT NOT NULL DEFAULT ''"),
        ("panchayat", "TEXT NOT NULL DEFAULT ''"),
        ("pin_code", "TEXT NOT NULL DEFAULT ''"),
        ("preferred_language", "TEXT NOT NULL DEFAULT 'Hindi'"),
        ("sms_consent", "INTEGER NOT NULL DEFAULT 0"),
        ("whatsapp_consent", "INTEGER NOT NULL DEFAULT 0"),
    ])

    conn.execute("DROP TABLE IF EXISTS shop_orders")
    conn.execute("DROP TABLE IF EXISTS shop_items")

    machines_sql = _table_sql(conn, "machines")
    if machines_sql and "CHECK (category IN" in machines_sql:
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("BEGIN")
            conn.execute("""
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
                )
            """)
            conn.execute("""
                INSERT INTO machines_new (id, unit_code, name, category, brand_model, deposit_amount, status, notes, created_at)
                SELECT id, unit_code, name, category, brand_model, deposit_amount, status, notes, created_at FROM machines
            """)
            conn.execute("DROP TABLE machines")
            conn.execute("ALTER TABLE machines_new RENAME TO machines")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    _add_missing_columns(conn, "machines", [
        ("rental_price", "REAL NOT NULL DEFAULT 0"),
        ("assigned_operator_id", "INTEGER"),
    ])

    _add_missing_columns(conn, "operators", [
        ("address", "TEXT NOT NULL DEFAULT ''"),
    ])

    _add_missing_columns(conn, "bookings", [
        ("address", "TEXT NOT NULL DEFAULT ''"),
        ("district", "TEXT NOT NULL DEFAULT ''"),
        ("panchayat", "TEXT NOT NULL DEFAULT ''"),
        ("pin_code", "TEXT NOT NULL DEFAULT ''"),
        ("source", "TEXT NOT NULL DEFAULT 'web'"),
        ("call_id", "INTEGER"),
        ("sms_consent", "INTEGER NOT NULL DEFAULT 0"),
        ("whatsapp_consent", "INTEGER NOT NULL DEFAULT 0"),
    ])

    conn.execute("DROP TABLE IF EXISTS shop_orders")
    conn.execute("DROP TABLE IF EXISTS shop_items")

    sms_sql = _table_sql(conn, "sms_messages")
    if sms_sql and ("'not_sent'" not in sms_sql or "'delivered'" not in sms_sql):
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("BEGIN")
            conn.execute("""
                CREATE TABLE sms_messages_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    booking_id INTEGER REFERENCES bookings(id) ON DELETE SET NULL,
                    recipient_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    recipient_phone TEXT NOT NULL,
                    recipient_name TEXT NOT NULL,
                    message_type TEXT NOT NULL CHECK (message_type IN (
                        'booking_confirmation', 'payment_reminder', 'payment_receipt', 'status_update'
                    )),
                    message_hindi TEXT NOT NULL,
                    source_language TEXT NOT NULL DEFAULT 'English/Hindi',
                    target_language TEXT NOT NULL DEFAULT 'Hindi',
                    gateway TEXT NOT NULL DEFAULT 'simulator',
                    status TEXT NOT NULL DEFAULT 'sent' CHECK (status IN (
                        'sent', 'queued', 'delivered', 'undelivered', 'failed', 'not_sent'
                    )),
                    provider_ref TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    updated_at TEXT
                )
            """)
            existing_sms = _table_columns(conn, "sms_messages")
            scol = lambda name, default: name if name in existing_sms else f"{default} AS {name}"
            conn.execute(f"""
                INSERT INTO sms_messages_new (
                    id, booking_id, recipient_user_id, recipient_phone, recipient_name,
                    message_type, message_hindi, source_language, target_language,
                    gateway, status, provider_ref, error_message, created_at, updated_at
                )
                SELECT
                    id, booking_id, recipient_user_id, recipient_phone, recipient_name,
                    message_type, message_hindi,
                    {scol('source_language', "'English/Hindi'")},
                    {scol('target_language', "'Hindi'")},
                    gateway, status, provider_ref,
                    {scol('error_message', "''")},
                    created_at,
                    {scol('updated_at', 'created_at')}
                FROM sms_messages
            """)
            conn.execute("DROP TABLE sms_messages")
            conn.execute("ALTER TABLE sms_messages_new RENAME TO sms_messages")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sms_booking ON sms_messages(booking_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sms_recipient ON sms_messages(recipient_user_id)")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    conn.execute("CREATE INDEX IF NOT EXISTS idx_bookings_source ON bookings(source)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_calls_status ON calls(status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_calls_phone ON calls(caller_phone)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_calls_created ON calls(created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_blocked_slots_date ON blocked_slots(block_date)")

    if conn.execute("SELECT COUNT(*) FROM time_slots").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO time_slots (machine_id, label, start_time, end_time, is_enabled) VALUES (NULL, ?, ?, ?, 1)",
            [
                ("8 AM – 10 AM", "08:00", "10:00"),
                ("10 AM – 12 PM", "10:00", "12:00"),
                ("12 PM – 2 PM", "12:00", "14:00"),
                ("2 PM – 4 PM", "14:00", "16:00"),
                ("4 PM – 6 PM", "16:00", "18:00"),
            ],
        )


def init_db() -> None:
    conn = get_connection()
    try:
        conn.executescript(SCHEMA_SQL)
        _migrate_constraints(conn)
        conn.commit()
    finally:
        conn.close()
