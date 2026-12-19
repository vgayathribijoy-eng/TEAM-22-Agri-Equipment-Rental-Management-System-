import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
DATABASE = os.path.join(INSTANCE_DIR, "dhartiflow.db")


DEFAULT_EQUIPMENT = [
    ("Tractor", "ट्रैक्टर", 1800.0, "Heavy-duty farm tractor for ploughing and haulage"),
    ("Rotavator", "रोटावेटर", 1200.0, "Rotary tiller for soil preparation"),
    ("Harvester", "हार्वेस्टर", 3500.0, "Combine harvester for paddy and grain crops"),
    ("Seed Drill", "सीड ड्रिल", 900.0, "Precision seed sowing machine"),
    ("Straw Reaper", "स्ट्रॉ रीपर", 2200.0, "Straw cutting and collecting implement"),
    ("Battery Sprayer", "बैटरी स्प्रेयर", 350.0, "Rechargeable agricultural sprayer"),
    ("Water Pump", "वॉटर पंप", 500.0, "Irrigation water pump set"),
]


def get_db():
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    db = sqlite3.connect(DATABASE, timeout=15.0)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 10000")
    return db


def _existing_columns(db, table_name):
    rows = db.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _add_missing_columns(db, table_name, columns):
    existing = _existing_columns(db, table_name)
    for col_name, col_def in columns:
        if col_name not in existing:
            db.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")


def format_booking_code(booking_id):
    return f"DF-{int(booking_id):04d}"


def upsert_farmer(db, data):
    """Create or update a farmer profile keyed by normalized 10-digit phone."""
    phone = str(data.get("phone", "")).strip()
    now = datetime.now().isoformat(timespec="seconds")

    existing = db.execute(
        "SELECT id FROM farmers WHERE phone = ?",
        (phone,),
    ).fetchone()

    if existing:
        farmer_id = existing["id"]
        db.execute(
            """
            UPDATE farmers
            SET name = ?,
                address = ?,
                district = ?,
                panchayat = ?,
                village = ?,
                pin_code = ?,
                preferred_language = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                data.get("name", "").strip(),
                data.get("address", "").strip(),
                data.get("district", "").strip(),
                data.get("panchayat", "").strip(),
                data.get("village", "").strip(),
                data.get("pin_code", "").strip(),
                data.get("preferred_language", "Malayalam").strip() or "Malayalam",
                now,
                farmer_id,
            ),
        )
        return farmer_id

    cursor = db.execute(
        """
        INSERT INTO farmers (
            name, phone, address, district, panchayat, village,
            pin_code, preferred_language, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data.get("name", "").strip(),
            phone,
            data.get("address", "").strip(),
            data.get("district", "").strip(),
            data.get("panchayat", "").strip(),
            data.get("village", "").strip(),
            data.get("pin_code", "").strip(),
            data.get("preferred_language", "Malayalam").strip() or "Malayalam",
            now,
            now,
        ),
    )
    return cursor.lastrowid


def init_db():
    """Create tables and apply safe non-destructive schema migrations."""
    os.makedirs(INSTANCE_DIR, exist_ok=True)

    db = get_db()
    try:
        # 1. Core tables (preserve original bookings & calls tables)
        db.execute("""
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                village TEXT,
                equipment TEXT,
                acres REAL DEFAULT 0,
                date TEXT,
                notes TEXT,
                status TEXT DEFAULT 'Pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT,
                name TEXT,
                status TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 2. Safe column migrations for bookings
        _add_missing_columns(db, "bookings", [
            ("booking_code", "TEXT"),
            ("farmer_id", "INTEGER"),
            ("address", "TEXT DEFAULT ''"),
            ("district", "TEXT DEFAULT ''"),
            ("panchayat", "TEXT DEFAULT ''"),
            ("pin_code", "TEXT DEFAULT ''"),
            ("start_date", "TEXT"),
            ("end_date", "TEXT"),
            ("number_of_days", "INTEGER DEFAULT 1"),
            ("booking_date", "TEXT"),
            ("daily_rate", "REAL DEFAULT 0"),
            ("total_amount", "REAL DEFAULT 0"),
            ("call_id", "INTEGER"),
            ("updated_at", "TEXT"),
        ])

        # 3. Safe column migrations for calls
        _add_missing_columns(db, "calls", [
            ("call_sid", "TEXT"),
            ("direction", "TEXT DEFAULT 'inbound'"),
            ("to_number", "TEXT DEFAULT ''"),
            ("source", "TEXT DEFAULT 'simulation'"),
            ("is_simulated", "INTEGER DEFAULT 1"),
            ("duration_seconds", "INTEGER DEFAULT 0"),
            ("answered_at", "TEXT"),
            ("ended_at", "TEXT"),
            ("notes", "TEXT DEFAULT ''"),
        ])

        # 4. Equipment catalog with daily rental pricing
        db.execute("""
            CREATE TABLE IF NOT EXISTS equipment (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                name_hi TEXT NOT NULL,
                daily_rate REAL NOT NULL CHECK (daily_rate >= 0),
                description TEXT DEFAULT '',
                active INTEGER DEFAULT 1
            )
        """)

        for name, name_hi, daily_rate, description in DEFAULT_EQUIPMENT:
            db.execute(
                """
                INSERT OR IGNORE INTO equipment (name, name_hi, daily_rate, description, active)
                VALUES (?, ?, ?, ?, 1)
                """,
                (name, name_hi, daily_rate, description),
            )

        # 5. Normalized farmer profiles
        db.execute("""
            CREATE TABLE IF NOT EXISTS farmers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE,
                address TEXT DEFAULT '',
                district TEXT DEFAULT '',
                panchayat TEXT DEFAULT '',
                village TEXT DEFAULT '',
                pin_code TEXT DEFAULT '',
                preferred_language TEXT DEFAULT 'Malayalam',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 6. SMS history & delivery tracking
        db.execute("""
            CREATE TABLE IF NOT EXISTS sms_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                booking_id INTEGER,
                booking_code TEXT DEFAULT '',
                farmer_name TEXT DEFAULT '',
                phone TEXT NOT NULL,
                message_text TEXT NOT NULL,
                source_language TEXT DEFAULT 'Malayalam',
                target_language TEXT DEFAULT 'Hindi',
                provider TEXT DEFAULT 'none',
                provider_sid TEXT DEFAULT '',
                delivery_status TEXT DEFAULT 'draft',
                error_message TEXT DEFAULT '',
                sent_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (booking_id) REFERENCES bookings(id) ON DELETE SET NULL
            )
        """)

        # 7. Helpful indexes
        db.execute("CREATE INDEX IF NOT EXISTS idx_bookings_phone ON bookings(phone)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_bookings_dates ON bookings(start_date, end_date)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_calls_sid ON calls(call_sid)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_calls_status ON calls(status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_sms_booking ON sms_messages(booking_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_sms_status ON sms_messages(delivery_status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_farmers_phone ON farmers(phone)")

        # 8. Backfill missing metadata on legacy booking rows without deleting data
        legacy_rows = db.execute(
            """
            SELECT id, name, phone, village, equipment, date, created_at,
                   booking_code, start_date, end_date, booking_date,
                   number_of_days, daily_rate, total_amount, farmer_id
            FROM bookings
            """
        ).fetchall()

        eq_rates = {
            row["name"]: float(row["daily_rate"])
            for row in db.execute("SELECT name, daily_rate FROM equipment").fetchall()
        }

        for row in legacy_rows:
            code = row["booking_code"] or format_booking_code(row["id"])
            start_d = row["start_date"] or row["date"]
            end_d = row["end_date"] or start_d
            book_d = row["booking_date"] or (
                str(row["created_at"])[:10] if row["created_at"] else start_d
            )
            days = int(row["number_of_days"] or 1)
            if days < 1:
                days = 1
            rate = float(row["daily_rate"] or eq_rates.get(row["equipment"], 0))
            total = float(row["total_amount"] or (rate * days))

            farmer_id = row["farmer_id"]
            if not farmer_id and row["phone"]:
                existing_farmer = db.execute(
                    "SELECT id FROM farmers WHERE phone = ?",
                    (str(row["phone"]).strip(),),
                ).fetchone()
                if existing_farmer:
                    farmer_id = existing_farmer["id"]
                else:
                    cur = db.execute(
                        """
                        INSERT INTO farmers (name, phone, village, preferred_language, created_at, updated_at)
                        VALUES (?, ?, ?, 'Malayalam', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                        """,
                        (row["name"], str(row["phone"]).strip(), row["village"] or ""),
                    )
                    farmer_id = cur.lastrowid

            db.execute(
                """
                UPDATE bookings
                SET booking_code = ?,
                    farmer_id = ?,
                    start_date = ?,
                    end_date = ?,
                    booking_date = ?,
                    number_of_days = ?,
                    daily_rate = ?,
                    total_amount = ?
                WHERE id = ?
                """,
                (code, farmer_id, start_d, end_d, book_d, days, rate, total, row["id"]),
            )

        db.commit()
    finally:
        db.close()
