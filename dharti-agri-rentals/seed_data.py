"""Seed realistic Indore-area data for Dharti Agri Rentals (idempotent)."""

import os
from datetime import date, timedelta
from werkzeug.security import generate_password_hash

from database import get_connection, init_db
from sms_service import build_booking_confirmation_hindi, build_payment_reminder_hindi


VILLAGES = [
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
]

SERVICE_TYPES = [
    (
        "tractor_rotavator",
        "Tractor + Rotavator",
        "ट्रैक्टर + रोटावेटर",
        "Breaks up soil with rotavator, includes tractor, operator and diesel to prepare field for sowing.",
        "hour",
        1000,
        0,
        1,
        0,
        1.0,
        "tractor",
        1,
    ),
    (
        "seed_drill",
        "Seed Drill",
        "सीड ड्रिल",
        "Sows soybean or wheat in straight rows at the right depth, pulled by our tractor with an operator.",
        "acre",
        900,
        0,
        1,
        1,
        0.75,
        "seed_drill",
        1,
    ),
    (
        "combine_harvester",
        "Combine Harvester",
        "कंबाइन हार्वेस्टर",
        "Cuts, threshes and cleans soybean or wheat crop in one pass, with a trained operator.",
        "acre",
        2000,
        0,
        1,
        0,
        0.6,
        "combine_harvester",
        1,
    ),
    (
        "small_tools",
        "Small Tools",
        "छोटे उपकरण (स्प्रेयर / पंप)",
        "Battery sprayers and water pumps taken home against a refundable security deposit.",
        "day",
        300,
        500,
        0,
        0,
        14.0,
        "battery_sprayer",
        1,
    ),
    (
        "straw_reaper",
        "Straw Reaper",
        "स्ट्रॉ रीपर (भूसा मशीन)",
        "Collects wheat straw and makes clean bhusa after harvest, pulled by our tractor with operator.",
        "acre",
        700,
        0,
        1,
        1,
        0.5,
        "straw_reaper",
        0,
    ),
]

MACHINES = [
    # 8 Tractors
    ("TR-01", "Tractor 1 (Mahindra 575 DI)", "tractor", "Mahindra 575 DI XP Plus", 0, "active", "With 6ft Rotavator"),
    ("TR-02", "Tractor 2 (John Deere 5050D)", "tractor", "John Deere 5050D 50HP", 0, "active", "With 6ft Rotavator"),
    ("TR-03", "Tractor 3 (Swaraj 744 FE)", "tractor", "Swaraj 744 FE 48HP", 0, "active", "With 6ft Rotavator"),
    ("TR-04", "Tractor 4 (Sonalika DI 750)", "tractor", "Sonalika DI 750 III", 0, "active", "With 7ft Rotavator"),
    ("TR-05", "Tractor 5 (Massey 241 DI)", "tractor", "Massey Ferguson 241 DI", 0, "active", "With 6ft Rotavator"),
    ("TR-06", "Tractor 6 (Kubota MU4501)", "tractor", "Kubota MU4501 45HP", 0, "active", "With 6ft Rotavator"),
    ("TR-07", "Tractor 7 (Powertrac Euro 50)", "tractor", "Powertrac Euro 50", 0, "active", "With 6ft Rotavator"),
    ("TR-08", "Tractor 8 (Eicher 485)", "tractor", "Eicher 485 45HP", 0, "active", "Light field & seed drill towing"),
    # 5 Seed Drills
    ("SD-01", "Seed Drill 1 (9-Tyne Zero Till)", "seed_drill", "Fieldking 9-Tyne", 0, "active", "Soybean & Wheat"),
    ("SD-02", "Seed Drill 2 (11-Tyne Multi-Crop)", "seed_drill", "Shaktiman 11-Tyne", 0, "active", "Straight row precision"),
    ("SD-03", "Seed Drill 3 (9-Tyne Automatic)", "seed_drill", "Garud 9-Tyne", 0, "active", "Soybean & Wheat"),
    ("SD-04", "Seed Drill 4 (11-Tyne Zero Till)", "seed_drill", "Dasmesh 11-Tyne", 0, "active", "Soybean & Wheat"),
    ("SD-05", "Seed Drill 5 (9-Tyne Heavy)", "seed_drill", "National 9-Tyne", 0, "active", "Soybean & Wheat"),
    # 2 Combine Harvesters
    ("CH-01", "Combine Harvester 1 (Kartar 4000)", "combine_harvester", "Kartar 4000 Multi-Crop", 0, "active", "Wheat & Soybean"),
    ("CH-02", "Combine Harvester 2 (Preet 987)", "combine_harvester", "Preet 987 Self-Propelled", 0, "active", "Wheat & Soybean"),
    # 2 Straw Reapers
    ("SR-01", "Straw Reaper 1 (Shaktiman)", "straw_reaper", "Shaktiman 57\" Bhusa", 0, "active", "Pulled by tractor"),
    ("SR-02", "Straw Reaper 2 (Fieldking)", "straw_reaper", "Fieldking FKSR 57\"", 0, "active", "Pulled by tractor"),
    # Small Tools Store (8 Battery Sprayers + 4 Water Pumps)
    ("BS-01", "Battery Sprayer 1 (16L)", "battery_sprayer", "Neptune 16L Dual Motor", 500, "active", "With charger"),
    ("BS-02", "Battery Sprayer 2 (16L)", "battery_sprayer", "Neptune 16L Dual Motor", 500, "active", "With charger"),
    ("BS-03", "Battery Sprayer 3 (18L)", "battery_sprayer", "KisanKraft 18L", 500, "active", "With charger"),
    ("BS-04", "Battery Sprayer 4 (16L)", "battery_sprayer", "Aspee 16L", 500, "active", "With charger"),
    ("BS-05", "Battery Sprayer 5 (16L)", "battery_sprayer", "Aspee 16L", 500, "active", "With charger"),
    ("BS-06", "Battery Sprayer 6 (18L)", "battery_sprayer", "KisanKraft 18L", 500, "active", "With charger"),
    ("BS-07", "Battery Sprayer 7 (16L)", "battery_sprayer", "Balwaan 16L", 500, "active", "With charger"),
    ("BS-08", "Battery Sprayer 8 (16L)", "battery_sprayer", "Balwaan 16L", 500, "active", "With charger"),
    ("WP-01", "Water Pump 1 (3HP Diesel)", "water_pump", "Kirloskar 3HP", 1000, "active", "With suction pipe"),
    ("WP-02", "Water Pump 2 (3HP Diesel)", "water_pump", "Kirloskar 3HP", 1000, "active", "With suction pipe"),
    ("WP-03", "Water Pump 3 (2HP Electric)", "water_pump", "Crompton 2HP", 1000, "active", "Submersible portable"),
    ("WP-04", "Water Pump 4 (3HP Diesel)", "water_pump", "Honda WB30X", 1000, "active", "Portable irrigation"),
]

# 10 Operators
OPERATORS = [
    ("OP-01", "Vikram Patidar", "9826200101", "tractor_rotavator,seed_drill,straw_reaper", "06:00", "20:00", 650, "Sanwer"),
    ("OP-02", "Suresh Chauhan", "9826200102", "tractor_rotavator,seed_drill,straw_reaper", "06:00", "20:00", 650, "Depalpur"),
    ("OP-03", "Mukesh Yadav", "9826200103", "tractor_rotavator,seed_drill", "06:00", "20:00", 600, "Hatod"),
    ("OP-04", "Dinesh Verma", "9826200104", "tractor_rotavator,seed_drill,straw_reaper", "06:00", "20:00", 620, "Kampel"),
    ("OP-05", "Santosh Rathore", "9826200105", "combine_harvester,tractor_rotavator", "06:00", "20:00", 850, "Sanwer"),
    ("OP-06", "Kailash Solanki", "9826200106", "combine_harvester,tractor_rotavator", "06:00", "20:00", 850, "Betma"),
    ("OP-07", "Pankaj Tiwari", "9826200107", "seed_drill,tractor_rotavator,straw_reaper", "06:00", "20:00", 620, "Khudel"),
    ("OP-08", "Babulal Parmar", "9826200108", "seed_drill,tractor_rotavator", "06:00", "20:00", 600, "Simrol"),
    ("OP-09", "Deepak Malviya", "9826200109", "tractor_rotavator,seed_drill", "06:00", "20:00", 600, "Mangliya"),
    ("OP-10", "Ravi Kushwah", "9826200110", "tractor_rotavator,straw_reaper,seed_drill", "06:00", "20:00", 620, "Rau"),
]

SAMPLE_CUSTOMERS = [
    ("9826111001", "Ramesh Patel", "Sanwer"),
    ("9826111002", "Suresh Patidar", "Depalpur"),
    ("9826111003", "Mahesh Choudhary", "Hatod"),
    ("9826111004", "Kishore Nagar", "Kampel"),
    ("9826111005", "Devendra Sharma", "Betma"),
    ("9826111006", "Harish Verma", "Simrol"),
    ("9826111007", "Mohan Solanki", "Khudel"),
    ("9826111008", "Govind Yadav", "Mangliya"),
    ("9826111009", "Prakash Jadhav", "Rau"),
    ("9826111010", "Narayan Meena", "Kshipra"),
    ("9826111011", "Shyamlal Joshi", "Barlai"),
    ("9826111012", "Ajay Thakur", "Pedmi"),
]


def ensure_worker_and_shop_seed(conn) -> None:
    """Idempotently seed sample worker account and farm shop items."""
    v_row = conn.execute("SELECT id FROM villages ORDER BY id LIMIT 1").fetchone()
    default_vid = v_row["id"] if v_row else None

    if not conn.execute("SELECT 1 FROM users WHERE phone = '9826111099'").fetchone():
        conn.execute(
            """
            INSERT INTO users (username, phone, name, role, village_id, password_hash)
            VALUES ('worker', '9826111099', 'Raju Verma (Worker)', 'worker', ?, ?)
            """,
            (default_vid, generate_password_hash("worker123")),
        )

    shop_count = conn.execute("SELECT COUNT(*) AS cnt FROM shop_items").fetchone()["cnt"]
    if shop_count == 0:
        items = [
            ("SP-NOZ", "Brass Sprayer Nozzle Set", "sprayer_parts", "set", 250, 40, "Heavy-duty dual nozzle kit for battery sprayers"),
            ("ENG-OIL", "Tractor Engine Oil (5L)", "lubricants", "can", 1450, 25, "15W-40 diesel engine oil for tractors"),
            ("SEED-WHT", "Certified Wheat Seeds (40 kg)", "seeds", "bag", 1600, 60, "High-yield Lokwan / Sharbati wheat seed bag"),
            ("SEED-SOY", "Soybean Seeds JS-9560 (30 kg)", "seeds", "bag", 2400, 50, "Early-maturing soybean seed bag for Kharif"),
            ("FERT-DAP", "DAP Fertilizer (50 kg)", "fertilizer", "bag", 1350, 45, "Di-ammonium Phosphate soil nutrient bag"),
            ("HOSE-20", "Water Pump Delivery Pipe (20m)", "pump_parts", "roll", 1100, 20, "Flexible 2-inch PVC delivery hose for water pump"),
            ("TOOL-KIT", "Field Mechanic Spanner & Safety Kit", "tools", "kit", 850, 30, "Gloves, safety glasses, and basic spanner set"),
        ]
        conn.executemany(
            "INSERT INTO shop_items (code, name, category, unit, price, stock, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
            items,
        )
    conn.commit()


def ensure_executive_account(conn) -> None:
    """Idempotently create the initial Executive account from env vars (dev fallback if unset)."""
    existing = conn.execute(
        "SELECT id FROM users WHERE role = 'executive' LIMIT 1"
    ).fetchone()
    if existing:
        return

    exec_email = os.environ.get("EXECUTIVE_EMAIL", "executive@dharti.in").strip().lower()
    exec_username = os.environ.get("EXECUTIVE_USERNAME", "executive").strip() or "executive"
    exec_phone = os.environ.get("EXECUTIVE_PHONE", "9826000003").strip() or "9826000003"
    exec_name = os.environ.get("EXECUTIVE_NAME", "Priya Nair (Executive)").strip() or "Priya Nair (Executive)"
    exec_password = os.environ.get("EXECUTIVE_PASSWORD", "exec123").strip() or "exec123"

    v_row = conn.execute("SELECT id FROM villages ORDER BY id LIMIT 1").fetchone()
    default_vid = v_row["id"] if v_row else None

    if not conn.execute(
        "SELECT 1 FROM users WHERE lower(username) = lower(?) OR phone = ? OR (email != '' AND lower(email) = ?)",
        (exec_username, exec_phone, exec_email),
    ).fetchone():
        conn.execute(
            """
            INSERT INTO users (
                username, phone, email, name, role, village_id,
                preferred_language, password_hash
            )
            VALUES (?, ?, ?, ?, 'executive', ?, 'Malayalam', ?)
            """,
            (exec_username, exec_phone, exec_email, exec_name, default_vid, generate_password_hash(exec_password)),
        )
        conn.commit()


def seed_database() -> None:
    init_db()
    conn = get_connection()
    try:
        already = conn.execute("SELECT COUNT(*) AS cnt FROM villages").fetchone()["cnt"]
        if already > 0:
            ensure_worker_and_shop_seed(conn)
            ensure_executive_account(conn)
            return

        # 1. Villages (40)
        conn.executemany(
            "INSERT INTO villages (name, tehsil, distance_km, estimated_farmers) VALUES (?, ?, ?, ?)",
            VILLAGES,
        )
        village_map = {
            r["name"]: r["id"]
            for r in conn.execute("SELECT id, name FROM villages").fetchall()
        }

        # 2. Service Types
        conn.executemany(
            """
            INSERT INTO service_types (
                code, name_en, name_hi, description_en, pricing_unit, rate,
                deposit_amount, requires_operator, requires_tractor,
                default_hours_per_unit, primary_category, is_primary
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            SERVICE_TYPES,
        )
        service_map = {
            r["code"]: dict(r)
            for r in conn.execute("SELECT * FROM service_types").fetchall()
        }

        # 3. Machines
        conn.executemany(
            """
            INSERT INTO machines (unit_code, name, category, brand_model, deposit_amount, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            MACHINES,
        )
        machine_map = {
            r["unit_code"]: dict(r)
            for r in conn.execute("SELECT * FROM machines").fetchall()
        }

        # 4. Operators (10)
        for code, name, phone, skills, s_start, s_end, wage, vname in OPERATORS:
            conn.execute(
                """
                INSERT INTO operators (code, name, phone, skills, shift_start, shift_end, daily_wage, village_id, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active')
                """,
                (code, name, phone, skills, s_start, s_end, wage, village_map[vname]),
            )
        op_map = {
            r["code"]: dict(r)
            for r in conn.execute("SELECT * FROM operators").fetchall()
        }

        # 5. Users: Admin, Owner, and 12 Sample Customers
        admin_hash = generate_password_hash("admin123")
        owner_hash = generate_password_hash("owner123")
        farmer_hash = generate_password_hash("farmer123")

        conn.execute(
            """
            INSERT INTO users (username, phone, name, role, village_id, password_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("admin", "9826000001", "Arjun Sharma (Admin)", "admin", village_map["Rau"], admin_hash),
        )
        admin_id = conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()["id"]

        conn.execute(
            """
            INSERT INTO users (username, phone, name, role, village_id, password_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("owner", "9826000002", "Rajendra Singh Patel (Owner)", "owner", village_map["Sanwer"], owner_hash),
        )

        cust_map = {}
        for phone, name, vname in SAMPLE_CUSTOMERS:
            cur = conn.execute(
                """
                INSERT INTO users (username, phone, name, role, village_id, password_hash)
                VALUES (NULL, ?, ?, 'customer', ?, ?)
                """,
                (phone, name, village_map[vname], farmer_hash),
            )
            cust_map[phone] = {"id": cur.lastrowid, "name": name, "phone": phone, "village": vname, "village_id": village_map[vname]}

        today = date.today()
        current_season = "Kharif (Soybean)" if 6 <= today.month <= 10 else "Rabi (Wheat)"
        current_crop = "Soybean" if "Kharif" in current_season else "Wheat"
        prev_season = "Rabi (Wheat)" if "Kharif" in current_season else "Kharif (Soybean)"
        prev_crop = "Wheat" if "Kharif" in current_season else "Soybean"

        # Helper to insert booking + payment + Hindi SMS cleanly
        seq_counter = {}

        def add_booking(
            *,
            days_offset: int,
            customer_phone: str,
            service_code: str,
            unit_code: str,
            coupled_tractor_code: str | None,
            op_code: str | None,
            start_time: str,
            end_time: str,
            duration_hours: float,
            acres: float,
            quantity: float,
            payment_method: str,
            paid_fraction: float,
            status: str,
            crop: str = current_crop,
            season: str = current_season,
            field_notes: str = "",
            reminders: int = 0,
        ):
            b_date = (today + timedelta(days=days_offset)).isoformat()
            st = service_map[service_code]
            cust = cust_map[customer_phone]
            m = machine_map[unit_code]
            tr = machine_map[coupled_tractor_code] if coupled_tractor_code else None
            op = op_map[op_code] if op_code else None

            unit = st["pricing_unit"]
            e_date = (today + timedelta(days=days_offset + max(0, int(quantity) - 1))).isoformat() if unit == "day" else b_date
            rate = float(st["rate"])
            subtotal = round(rate * float(quantity), 2)
            deposit = float(m["deposit_amount"]) if service_code == "small_tools" else 0.0
            total = round(subtotal + deposit, 2)
            paid_amt = round(total * paid_fraction, 2)
            if paid_amt >= total - 0.01:
                pay_status = "paid"
                paid_amt = total
            elif paid_amt > 0:
                pay_status = "partial"
            else:
                pay_status = "unpaid"

            ymd = b_date.replace("-", "")[2:]
            seq_counter[ymd] = seq_counter.get(ymd, 0) + 1
            b_code = f"DA-{ymd}-{seq_counter[ymd]:03d}"

            hours_logged = float(quantity) if unit == "hour" else float(duration_hours if unit == "acre" else 0)
            acres_logged = float(quantity) if unit == "acre" else float(acres)
            days_logged = float(quantity) if unit == "day" else 0.0
            upi_ref = f"UPI{ymd}{seq_counter[ymd]:04d}" if (payment_method == "UPI" and paid_amt > 0) else ""
            last_rem = (today - timedelta(days=1)).isoformat() + " 10:30:00" if reminders > 0 else None

            cur = conn.execute(
                """
                INSERT INTO bookings (
                    booking_code, customer_id, farmer_name, farmer_phone, village_id,
                    crop, season, land_acres, service_type_id, machine_id,
                    coupled_tractor_id, operator_id, booking_date, end_date,
                    start_time, end_time, duration_hours, billing_unit, quantity,
                    hours_logged, acres_logged, days_logged, rate, subtotal,
                    deposit_amount, total_amount, payment_method, payment_status,
                    paid_amount, upi_ref, status, field_notes, sms_sent_at,
                    reminder_count, last_reminder_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    b_code, cust["id"], cust["name"], cust["phone"], cust["village_id"],
                    crop, season, acres, st["id"], m["id"],
                    tr["id"] if tr else None, op["id"] if op else None,
                    b_date, e_date, start_time, end_time, duration_hours, unit, quantity,
                    hours_logged, acres_logged, days_logged, rate, subtotal,
                    deposit, total, payment_method, pay_status,
                    paid_amt, upi_ref, status, field_notes,
                    f"{b_date} {start_time}:00", reminders, last_rem,
                ),
            )
            booking_id = cur.lastrowid

            if paid_amt > 0:
                conn.execute(
                    """
                    INSERT INTO payments (booking_id, customer_id, amount, method, reference, note, recorded_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        booking_id, cust["id"], paid_amt, payment_method, upi_ref,
                        "Seeded payment record", admin_id,
                    ),
                )

            # Log booking confirmation Hindi SMS
            sms_payload = {
                "booking_code": b_code,
                "farmer_name": cust["name"],
                "service_name_hi": st["name_hi"],
                "unit_code": unit_code,
                "coupled_tractor_code": coupled_tractor_code,
                "booking_date": b_date,
                "end_date": e_date,
                "start_time": start_time,
                "end_time": end_time,
                "village_name": cust["village"],
                "crop": crop,
                "land_acres": acres,
                "operator_name": op["name"] if op else None,
                "operator_phone": op["phone"] if op else None,
                "billing_unit": unit,
                "quantity": quantity,
                "subtotal": subtotal,
                "deposit_amount": deposit,
                "total_amount": total,
                "payment_method": payment_method,
            }
            msg_hi = build_booking_confirmation_hindi(sms_payload)
            conn.execute(
                """
                INSERT INTO sms_messages (
                    booking_id, recipient_user_id, recipient_phone, recipient_name,
                    message_type, message_hindi, gateway, status, provider_ref, created_at
                ) VALUES (?, ?, ?, ?, 'booking_confirmation', ?, 'simulator', 'sent', ?, ?)
                """,
                (booking_id, cust["id"], cust["phone"], cust["name"], msg_hi, f"SIM-{b_code}", f"{b_date} 06:30:00"),
            )
            if reminders > 0 and pay_status != "paid":
                rem_msg = build_payment_reminder_hindi(cust["name"], total - paid_amt, 1)
                conn.execute(
                    """
                    INSERT INTO sms_messages (
                        booking_id, recipient_user_id, recipient_phone, recipient_name,
                        message_type, message_hindi, gateway, status, provider_ref, created_at
                    ) VALUES (?, ?, ?, ?, 'payment_reminder', ?, 'simulator', 'sent', ?, ?)
                    """,
                    (booking_id, cust["id"], cust["phone"], cust["name"], rem_msg, f"SIM-REM-{b_code}", last_rem),
                )

        # ---- TODAY's bookings (non-overlapping per machine & operator!) ----
        add_booking(
            days_offset=0, customer_phone="9826111001", service_code="tractor_rotavator",
            unit_code="TR-01", coupled_tractor_code=None, op_code="OP-01",
            start_time="07:00", end_time="10:00", duration_hours=3, acres=4.0, quantity=3,
            payment_method="UPI", paid_fraction=1.0, status="completed",
            field_notes="Near Hanuman Mandir road, plot 2",
        )
        add_booking(
            days_offset=0, customer_phone="9826111002", service_code="seed_drill",
            unit_code="SD-01", coupled_tractor_code="TR-02", op_code="OP-02",
            start_time="08:00", end_time="11:00", duration_hours=3, acres=4.0, quantity=4.0,
            payment_method="COD", paid_fraction=0.0, status="in_progress",
            field_notes="Behind school well", reminders=1,
        )
        add_booking(
            days_offset=0, customer_phone="9826111003", service_code="combine_harvester",
            unit_code="CH-01", coupled_tractor_code=None, op_code="OP-05",
            start_time="09:00", end_time="12:00", duration_hours=3, acres=5.0, quantity=5.0,
            payment_method="COD", paid_fraction=0.5, status="confirmed",
            field_notes="Highway touch field",
        )
        add_booking(
            days_offset=0, customer_phone="9826111004", service_code="tractor_rotavator",
            unit_code="TR-03", coupled_tractor_code=None, op_code="OP-03",
            start_time="13:00", end_time="16:00", duration_hours=3, acres=3.5, quantity=3,
            payment_method="UPI", paid_fraction=1.0, status="confirmed",
        )
        add_booking(
            days_offset=0, customer_phone="9826111005", service_code="small_tools",
            unit_code="BS-01", coupled_tractor_code=None, op_code=None,
            start_time="06:00", end_time="20:00", duration_hours=14, acres=2.0, quantity=2,
            payment_method="UPI", paid_fraction=1.0, status="in_progress",
            field_notes="Sprayer taken home with charger",
        )
        add_booking(
            days_offset=0, customer_phone="9826111006", service_code="seed_drill",
            unit_code="SD-02", coupled_tractor_code="TR-04", op_code="OP-04",
            start_time="14:00", end_time="17:00", duration_hours=3, acres=4.0, quantity=4.0,
            payment_method="COD", paid_fraction=0.0, status="confirmed",
        )

        # ---- TOMORROW's bookings (shows booked slots on tomorrow's board too) ----
        add_booking(
            days_offset=1, customer_phone="9826111007", service_code="tractor_rotavator",
            unit_code="TR-01", coupled_tractor_code=None, op_code="OP-01",
            start_time="07:00", end_time="11:00", duration_hours=4, acres=5.0, quantity=4,
            payment_method="COD", paid_fraction=0.0, status="confirmed",
        )
        add_booking(
            days_offset=1, customer_phone="9826111008", service_code="combine_harvester",
            unit_code="CH-02", coupled_tractor_code=None, op_code="OP-06",
            start_time="08:00", end_time="11:30", duration_hours=3.5, acres=6.0, quantity=6.0,
            payment_method="UPI", paid_fraction=1.0, status="confirmed",
        )

        # ---- THIS WEEK bookings (completed, mixed paid/unpaid/partial) ----
        week_jobs = [
            (-1, "9826111001", "seed_drill", "SD-03", "TR-05", "OP-07", "07:00", "10:00", 3, 4.0, 4.0, "COD", 0.0, "completed", 1),
            (-2, "9826111002", "tractor_rotavator", "TR-02", None, "OP-02", "08:00", "12:00", 4, 5.0, 4, "UPI", 1.0, "completed", 0),
            (-2, "9826111009", "combine_harvester", "CH-01", None, "OP-05", "09:00", "13:00", 4, 6.0, 6.0, "COD", 0.0, "completed", 2),
            (-3, "9826111010", "tractor_rotavator", "TR-06", None, "OP-09", "07:00", "10:00", 3, 3.5, 3, "UPI", 1.0, "completed", 0),
            (-3, "9826111011", "seed_drill", "SD-04", "TR-07", "OP-08", "10:00", "13:00", 3, 4.0, 4.0, "COD", 0.5, "completed", 1),
            (-4, "9826111004", "small_tools", "WP-01", None, None, "06:00", "20:00", 14, 3.0, 2, "COD", 0.0, "completed", 1),
            (-4, "9826111012", "straw_reaper", "SR-01", "TR-08", "OP-10", "13:00", "15:30", 2.5, 5.0, 5.0, "UPI", 1.0, "completed", 0),
        ]
        for row in week_jobs:
            (doff, cph, sc, uc, trc, opc, stt, ent, dur, ac, qty, pm, pf, stat, rem) = row
            add_booking(
                days_offset=doff, customer_phone=cph, service_code=sc, unit_code=uc,
                coupled_tractor_code=trc, op_code=opc, start_time=stt, end_time=ent,
                duration_hours=dur, acres=ac, quantity=qty, payment_method=pm,
                paid_fraction=pf, status=stat, reminders=rem,
            )

        # ---- EARLIER THIS SEASON bookings ----
        season_jobs = [
            (-10, "9826111003", "tractor_rotavator", "TR-01", None, "OP-01", "07:00", "11:00", 4, 5.0, 4, "UPI", 1.0, "completed", 0),
            (-12, "9826111005", "seed_drill", "SD-01", "TR-03", "OP-03", "08:00", "12:00", 4, 5.0, 5.0, "COD", 0.0, "completed", 2),
            (-14, "9826111006", "combine_harvester", "CH-02", None, "OP-06", "09:00", "14:00", 5, 8.0, 8.0, "UPI", 1.0, "completed", 0),
            (-16, "9826111007", "tractor_rotavator", "TR-04", None, "OP-04", "07:00", "10:00", 3, 4.0, 3, "UPI", 1.0, "completed", 0),
            (-18, "9826111008", "seed_drill", "SD-05", "TR-02", "OP-02", "08:00", "11:00", 3, 4.0, 4.0, "COD", 1.0, "completed", 0),
            (-20, "9826111010", "combine_harvester", "CH-01", None, "OP-05", "08:00", "12:00", 4, 7.0, 7.0, "COD", 0.0, "completed", 1),
            (-22, "9826111011", "tractor_rotavator", "TR-05", None, "OP-07", "12:00", "16:00", 4, 5.0, 4, "UPI", 1.0, "completed", 0),
            (-24, "9826111012", "small_tools", "BS-02", None, None, "06:00", "20:00", 14, 2.5, 3, "UPI", 1.0, "completed", 0),
            (-26, "9826111009", "straw_reaper", "SR-02", "TR-06", "OP-09", "09:00", "12:00", 3, 6.0, 6.0, "COD", 1.0, "completed", 0),
            (-28, "9826111001", "tractor_rotavator", "TR-07", None, "OP-08", "07:00", "11:00", 4, 5.0, 4, "UPI", 1.0, "completed", 0),
            # A few historical opposite-season jobs for season filter richness
            (-135, "9826111002", "combine_harvester", "CH-01", None, "OP-05", "08:00", "12:00", 4, 6.0, 6.0, "UPI", 1.0, "completed", 0),
            (-140, "9826111004", "seed_drill", "SD-02", "TR-08", "OP-10", "08:00", "11:30", 3.5, 5.0, 5.0, "COD", 1.0, "completed", 0),
        ]
        for idx, row in enumerate(season_jobs):
            (doff, cph, sc, uc, trc, opc, stt, ent, dur, ac, qty, pm, pf, stat, rem) = row
            is_prev = idx >= 10
            add_booking(
                days_offset=doff, customer_phone=cph, service_code=sc, unit_code=uc,
                coupled_tractor_code=trc, op_code=opc, start_time=stt, end_time=ent,
                duration_hours=dur, acres=ac, quantity=qty, payment_method=pm,
                paid_fraction=pf, status=stat,
                crop=prev_crop if is_prev else current_crop,
                season=prev_season if is_prev else current_season,
                reminders=rem,
            )

        # 6. Running Costs / Expenses per machine across Today, Week, Season
        expense_rows = [
            (0, "TR-01", "diesel", 1200, "Diesel refill 13L"),
            (0, "TR-02", "diesel", 1100, "Diesel refill 12L"),
            (0, "CH-01", "diesel", 2400, "Harvester diesel 26L"),
            (0, "OP-01" if False else "TR-03", "operator_wage", 650, "Operator shift wage"),
            (-1, "SD-03", "maintenance", 450, "Tyne tightening & greasing"),
            (-1, "TR-05", "diesel", 1050, "Diesel refill"),
            (-2, "CH-01", "repair", 1800, "Cutter bar blade replacement"),
            (-2, "TR-02", "diesel", 1400, "Diesel refill"),
            (-3, "TR-06", "oil_filter", 900, "Engine oil & filter change"),
            (-3, "SD-04", "maintenance", 350, "Seed tube inspection"),
            (-4, "WP-01", "repair", 400, "Seal gasket replacement"),
            (-4, "SR-01", "diesel", 800, "Tractor pulling fuel share"),
            (-10, "TR-01", "diesel", 1500, "Diesel refill"),
            (-12, "SD-01", "maintenance", 600, "Chain lubrication & calibration"),
            (-14, "CH-02", "diesel", 3200, "Full day diesel"),
            (-14, "CH-02", "operator_wage", 850, "Specialist operator wage"),
            (-16, "TR-04", "diesel", 1300, "Diesel refill"),
            (-18, "SD-05", "repair", 750, "Wheel bearing replacement"),
            (-20, "CH-01", "diesel", 2600, "Harvester diesel"),
            (-22, "TR-05", "operator_wage", 650, "Operator wage"),
            (-24, "BS-02", "maintenance", 200, "Nozzle kit & battery check"),
            (-26, "SR-02", "repair", 1100, "Blower belt replacement"),
            (-28, "TR-07", "diesel", 1450, "Diesel refill"),
        ]
        for doff, ucode, cat, amt, desc in expense_rows:
            ed = (today + timedelta(days=doff)).isoformat()
            conn.execute(
                """
                INSERT INTO expenses (machine_id, expense_date, season, category, amount, description, recorded_by)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (machine_map[ucode]["id"], ed, current_season, cat, amt, desc, admin_id),
            )

        conn.commit()
        ensure_worker_and_shop_seed(conn)
        ensure_executive_account(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    seed_database()
    print("Database initialized and seeded successfully.")
