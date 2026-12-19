"""Database setup and helper functions for the Agricultural Equipment Rental System."""

import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agri_rental.db")


def get_connection():
    """Create and return a SQLite database connection with foreign keys enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create tables if they do not exist and seed initial equipment on first launch."""
    conn = get_connection()
    try:
        cursor = conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                mobile TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL,
                address TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS equipment (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                daily_rate REAL NOT NULL,
                is_available INTEGER NOT NULL DEFAULT 1,
                description TEXT NOT NULL
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                equipment_id INTEGER NOT NULL,
                booking_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                duration_days INTEGER NOT NULL,
                total_cost REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'Active',
                created_at TEXT NOT NULL,
                returned_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (equipment_id) REFERENCES equipment (id)
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                booking_id INTEGER,
                channel TEXT NOT NULL,
                recipient TEXT NOT NULL,
                subject TEXT,
                message TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (booking_id) REFERENCES bookings (id)
            )
            """
        )

        cursor.execute("SELECT COUNT(*) FROM equipment")
        count = cursor.fetchone()[0]
        if count == 0:
            _seed_equipment(cursor)

        conn.commit()
    finally:
        conn.close()


def _seed_equipment(cursor):
    """Populate the initial inventory of agricultural equipment."""
    inventory = [
        ("Tractor", 10, 1500.0, "Heavy-duty farm tractor for ploughing and haulage"),
        ("Lawn Mower", 10, 400.0, "Petrol-powered mower for grass and orchard maintenance"),
        ("Seed Drill", 5, 800.0, "Multi-row seed drill for uniform sowing"),
        ("Combine Harvester", 2, 4500.0, "High-capacity machine for harvesting and threshing"),
        ("Straw Reaper", 2, 2200.0, "Collects and chops crop residue after harvesting"),
        ("Rotavator", 5, 1000.0, "Rotary tiller for soil preparation and mixing"),
    ]

    rows = []
    for category, quantity, daily_rate, description in inventory:
        for i in range(1, quantity + 1):
            name = f"{category} #{i}"
            rows.append((name, category, daily_rate, 1, description))

    cursor.executemany(
        """
        INSERT INTO equipment (name, category, daily_rate, is_available, description)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows,
    )
