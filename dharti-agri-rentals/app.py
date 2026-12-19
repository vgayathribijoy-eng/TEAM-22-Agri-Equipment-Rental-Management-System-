"""Flask backend for Dharti Agri Rentals — farm machinery rental management system."""

import csv
import functools
import io
import os
import re
import urllib.parse
from datetime import date, datetime, timedelta

from flask import (
    Flask,
    Response,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from booking_engine import (
    WORK_END_HOUR,
    WORK_START_HOUR,
    check_slot_options,
    determine_season,
    generate_booking_code,
    get_day_availability_board,
    time_to_minutes,
)
from database import get_connection
from seed_data import seed_database
from sms_service import (
    build_booking_confirmation_hindi,
    build_payment_receipt_hindi,
    build_payment_reminder_hindi,
    dispatch_hindi_sms,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dharti-agri-rentals-indore-secret-2026")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

DHARTI_UPI_ID = os.environ.get("DHARTI_UPI_ID", "dhartiagri@upi")
DHARTI_UPI_NAME = os.environ.get("DHARTI_UPI_NAME", "Dharti Agri Rentals")


@app.context_processor
def inject_language():
    lang = request.cookies.get("dharti_lang", "en")
    if lang not in ("en", "hi"):
        lang = "en"
    return {"lang": lang}


# Initialize & seed database idempotently on startup
seed_database()


# ---------------------------------------------------------------------------
# Helpers & Auth Decorators
# ---------------------------------------------------------------------------

def get_db():
    if "db" not in g:
        g.db = get_connection()
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    row = get_db().execute(
        """
        SELECT u.id, u.username, u.phone, u.name, u.role, u.village_id,
               v.name AS village_name, u.created_at
        FROM users u
        LEFT JOIN villages v ON v.id = u.village_id
        WHERE u.id = ?
        """,
        (uid,),
    ).fetchone()
    return dict(row) if row else None


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits


def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Please log in to continue."}), 401
            return redirect(url_for("login_page", next=request.path))
        g.user = user
        return fn(*args, **kwargs)
    return wrapper


def roles_required(*roles):
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Please log in to continue."}), 401
                return redirect(url_for("login_page", next=request.path))
            if user["role"] not in roles:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Access denied for your account role."}), 403
                return redirect(url_for("home_for_role", role=user["role"]))
            g.user = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def fetch_full_booking(conn, booking_id: int) -> dict | None:
    row = conn.execute(
        """
        SELECT b.*,
               v.name AS village_name, v.tehsil AS village_tehsil,
               st.code AS service_code, st.name_en AS service_name_en,
               st.name_hi AS service_name_hi, st.pricing_unit,
               m.unit_code, m.name AS machine_name, m.category AS machine_category,
               tr.unit_code AS coupled_tractor_code, tr.name AS coupled_tractor_name,
               op.code AS operator_code, op.name AS operator_name, op.phone AS operator_phone
        FROM bookings b
        JOIN villages v ON v.id = b.village_id
        JOIN service_types st ON st.id = b.service_type_id
        JOIN machines m ON m.id = b.machine_id
        LEFT JOIN machines tr ON tr.id = b.coupled_tractor_id
        LEFT JOIN operators op ON op.id = b.operator_id
        WHERE b.id = ?
        """,
        (booking_id,),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["due_amount"] = round(max(0.0, float(d["total_amount"]) - float(d["paid_amount"])), 2)
    return d


def make_upi_link(amount: float, note: str) -> str:
    params = urllib.parse.urlencode({
        "pa": DHARTI_UPI_ID,
        "pn": DHARTI_UPI_NAME,
        "am": f"{float(amount):.2f}",
        "cu": "INR",
        "tn": note[:60],
    })
    return f"upi://pay?{params}"


def period_date_bounds(period: str) -> tuple[str, str, str]:
    today = date.today()
    if period == "today":
        s = today.isoformat()
        return s, s, f"Today ({today.strftime('%d %b %Y')})"
    if period == "week":
        start = today - timedelta(days=6)
        return start.isoformat(), today.isoformat(), f"This Week ({start.strftime('%d %b')} – {today.strftime('%d %b %Y')})"
    # season (current season window: ~150 days or all within season)
    if 6 <= today.month <= 10:
        start = date(today.year, 6, 1)
        label = f"Kharif Season (Soybean, {today.year})"
    else:
        start = date(today.year, 10, 15) if today.month >= 11 else date(today.year - 1, 10, 15)
        label = f"Rabi Season (Wheat, {start.year}–{start.year + 1})"
    end = today + timedelta(days=7)  # include upcoming confirmed bookings inside season view
    return start.isoformat(), end.isoformat(), label


def sms_gateway_mode() -> str:
    if os.environ.get("FAST2SMS_API_KEY", "").strip():
        return "fast2sms"
    if os.environ.get("TWILIO_ACCOUNT_SID", "").strip() and os.environ.get("TWILIO_AUTH_TOKEN", "").strip():
        return "twilio"
    return "simulator"


# ---------------------------------------------------------------------------
# HTML Page Routes
# ---------------------------------------------------------------------------

@app.route("/go/<role>")
def home_for_role(role: str):
    if role == "admin":
        return redirect(url_for("admin_page"))
    if role == "owner":
        return redirect(url_for("owner_page"))
    return redirect(url_for("customer_page"))


@app.route("/")
def index_page():
    return render_template("index.html", user=current_user())


@app.route("/login")
def login_page():
    user = current_user()
    if user and request.args.get("switch") != "1":
        return redirect(url_for("home_for_role", role=user["role"]))
    return render_template("login.html", user=user)


@app.route("/availability")
@login_required
def availability_page():
    return render_template("availability.html", user=g.user)


@app.route("/customer")
@roles_required("customer", "admin")
def customer_page():
    return render_template("customer.html", user=g.user)


@app.route("/admin")
@roles_required("admin")
def admin_page():
    return render_template("admin.html", user=g.user)


@app.route("/owner")
@roles_required("owner", "admin")
def owner_page():
    return render_template("owner.html", user=g.user)


@app.route("/bill/<int:customer_id>")
@login_required
def bill_page(customer_id: int):
    if g.user["role"] == "customer" and g.user["id"] != customer_id:
        abort(403)
    return render_template("bill.html", user=g.user, customer_id=customer_id)


# ---------------------------------------------------------------------------
# Auth API
# ---------------------------------------------------------------------------

@app.post("/api/auth/register")
def api_register():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    phone = normalize_phone(data.get("phone", ""))
    password = str(data.get("password", ""))
    village_id = data.get("village_id")

    if len(name) < 2:
        return jsonify({"error": "Please enter your full name."}), 400
    if len(phone) != 10:
        return jsonify({"error": "Please enter a valid 10-digit mobile number."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400
    if not village_id:
        return jsonify({"error": "Please select your village."}), 400

    db = get_db()
    village = db.execute("SELECT id, name FROM villages WHERE id = ?", (village_id,)).fetchone()
    if not village:
        return jsonify({"error": "Selected village was not found."}), 400

    if db.execute("SELECT 1 FROM users WHERE phone = ?", (phone,)).fetchone():
        return jsonify({"error": "An account with this phone number already exists. Please log in."}), 409

    cur = db.execute(
        """
        INSERT INTO users (username, phone, name, role, village_id, password_hash)
        VALUES (NULL, ?, ?, 'customer', ?, ?)
        """,
        (phone, name, int(village_id), generate_password_hash(password)),
    )
    db.commit()
    session["user_id"] = cur.lastrowid
    user = current_user()
    return jsonify({"user": user, "redirect": "/customer"}), 201


@app.post("/api/auth/login")
def api_login():
    data = request.get_json(silent=True) or {}
    identifier = str(data.get("identifier", "")).strip()
    password = str(data.get("password", ""))

    if not identifier or not password:
        return jsonify({"error": "Please enter your phone number/username and password."}), 400

    db = get_db()
    digits = normalize_phone(identifier)
    row = db.execute(
        """
        SELECT * FROM users
        WHERE lower(username) = lower(?) OR phone = ? OR phone = ?
        LIMIT 1
        """,
        (identifier, identifier, digits),
    ).fetchone()

    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify({"error": "Invalid phone number/username or password."}), 401

    session["user_id"] = row["id"]
    user = current_user()
    redirects = {"customer": "/customer", "admin": "/admin", "owner": "/owner"}
    return jsonify({"user": user, "redirect": redirects.get(user["role"], "/")})


@app.post("/api/auth/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/auth/me")
def api_me():
    return jsonify({"user": current_user()})


# ---------------------------------------------------------------------------
# Public Reference & Availability API
# ---------------------------------------------------------------------------

@app.get("/api/meta")
def api_meta():
    db = get_db()
    villages = [dict(r) for r in db.execute("SELECT * FROM villages ORDER BY name").fetchall()]
    services = [dict(r) for r in db.execute("SELECT * FROM service_types ORDER BY is_primary DESC, id ASC").fetchall()]
    fleet_counts = {
        r["category"]: r["cnt"]
        for r in db.execute(
            "SELECT category, COUNT(*) AS cnt FROM machines WHERE status != 'retired' GROUP BY category"
        ).fetchall()
    }
    active_ops = db.execute("SELECT COUNT(*) AS cnt FROM operators WHERE status = 'active'").fetchone()["cnt"]
    total_ops = db.execute("SELECT COUNT(*) AS cnt FROM operators").fetchone()["cnt"]
    return jsonify({
        "villages": villages,
        "services": services,
        "fleet_counts": fleet_counts,
        "active_operators": active_ops,
        "total_operators": total_ops,
        "today": date.today().isoformat(),
        "current_season": determine_season(date.today().isoformat()),
        "work_hours": {"start": WORK_START_HOUR, "end": WORK_END_HOUR},
        "upi_id": DHARTI_UPI_ID,
        "upi_name": DHARTI_UPI_NAME,
        "sms_gateway": sms_gateway_mode(),
    })


@app.get("/api/availability")
@login_required
def api_availability_board():
    target_date = request.args.get("date") or date.today().isoformat()
    try:
        datetime.strptime(target_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD."}), 400
    service_code = request.args.get("service_code") or None
    board = get_day_availability_board(get_db(), target_date, service_code)
    return jsonify(board)


@app.post("/api/availability/check")
@login_required
def api_availability_check():
    data = request.get_json(silent=True) or {}
    service_code = data.get("service_code", "tractor_rotavator")
    booking_date = data.get("booking_date") or date.today().isoformat()
    start_time = data.get("start_time") or "07:00"
    try:
        quantity = float(data.get("quantity", 1))
        if quantity <= 0:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "Quantity (hours, acres, or days) must be greater than zero."}), 400

    req_hours = data.get("requested_hours")
    pref_machine = data.get("machine_id") or None
    pref_tool_cat = data.get("tool_category") or None
    pref_op = data.get("operator_id") or None

    db = get_db()
    service = db.execute("SELECT * FROM service_types WHERE code = ?", (service_code,)).fetchone()
    if not service:
        return jsonify({"error": "Unknown service type."}), 400

    try:
        datetime.strptime(booking_date, "%Y-%m-%d")
        if service["pricing_unit"] != "day":
            time_to_minutes(start_time)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    res = check_slot_options(
        db,
        service_row=service,
        booking_date=booking_date,
        start_time=start_time,
        quantity=quantity,
        requested_hours=float(req_hours) if req_hours else None,
        preferred_machine_id=int(pref_machine) if pref_machine else None,
        preferred_tool_category=pref_tool_cat,
        preferred_operator_id=int(pref_op) if pref_op else None,
    )
    res["upi_id"] = DHARTI_UPI_ID
    res["upi_link"] = make_upi_link(res["pricing"]["total_amount"], f"Dharti {service['name_en']} {booking_date}")
    # Strip operator phone numbers from unauthenticated availability preview
    if not current_user() or current_user()["role"] == "customer":
        for op in res.get("free_operators", []):
            op.pop("phone", None)
            op.pop("daily_wage", None)
        if res.get("selected_operator"):
            res["selected_operator"].pop("daily_wage", None)
    return jsonify(res)


# ---------------------------------------------------------------------------
# Bookings API
# ---------------------------------------------------------------------------

@app.get("/api/bookings")
@login_required
def api_list_bookings():
    db = get_db()
    params = []
    clauses = []

    if g.user["role"] == "customer":
        clauses.append("b.customer_id = ?")
        params.append(g.user["id"])
    else:
        if request.args.get("date"):
            clauses.append("b.booking_date = ?")
            params.append(request.args["date"])
        if request.args.get("status"):
            clauses.append("b.status = ?")
            params.append(request.args["status"])
        if request.args.get("payment_status"):
            clauses.append("b.payment_status = ?")
            params.append(request.args["payment_status"])
        if request.args.get("village_id"):
            clauses.append("b.village_id = ?")
            params.append(int(request.args["village_id"]))
        if request.args.get("service_code"):
            clauses.append("st.code = ?")
            params.append(request.args["service_code"])
        if request.args.get("q"):
            like = f"%{request.args['q'].strip()}%"
            clauses.append("(b.booking_code LIKE ? OR b.farmer_name LIKE ? OR b.farmer_phone LIKE ? OR v.name LIKE ?)")
            params.extend([like, like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.execute(
        f"""
        SELECT b.*,
               v.name AS village_name,
               st.code AS service_code, st.name_en AS service_name_en, st.name_hi AS service_name_hi,
               m.unit_code, m.name AS machine_name, m.category AS machine_category,
               tr.unit_code AS coupled_tractor_code,
               op.code AS operator_code, op.name AS operator_name, op.phone AS operator_phone
        FROM bookings b
        JOIN villages v ON v.id = b.village_id
        JOIN service_types st ON st.id = b.service_type_id
        JOIN machines m ON m.id = b.machine_id
        LEFT JOIN machines tr ON tr.id = b.coupled_tractor_id
        LEFT JOIN operators op ON op.id = b.operator_id
        {where_sql}
        ORDER BY b.booking_date DESC, b.start_time DESC, b.id DESC
        LIMIT 250
        """,
        params,
    ).fetchall()

    result = []
    for r in rows:
        d = dict(r)
        d["due_amount"] = round(max(0.0, float(d["total_amount"]) - float(d["paid_amount"])), 2)
        result.append(d)
    return jsonify({"bookings": result})


@app.post("/api/bookings")
@login_required
def api_create_booking():
    data = request.get_json(silent=True) or {}
    db = get_db()

    service_code = str(data.get("service_code", "")).strip()
    booking_date = str(data.get("booking_date", "")).strip()
    start_time = str(data.get("start_time", "07:00")).strip()
    crop = str(data.get("crop", "Wheat")).strip()
    payment_method = str(data.get("payment_method", "COD")).upper().strip()
    field_notes = str(data.get("field_notes", "")).strip()
    upi_ref = str(data.get("upi_ref", "")).strip()
    pay_now = bool(data.get("pay_now", False))
    tool_category = data.get("tool_category") or None
    pref_machine_id = data.get("machine_id") or None
    pref_operator_id = data.get("operator_id") or None
    req_hours = data.get("requested_hours") or None

    if payment_method not in ("UPI", "COD"):
        return jsonify({"error": "Payment method must be UPI or COD."}), 400

    try:
        datetime.strptime(booking_date, "%Y-%m-%d")
        quantity = float(data.get("quantity", 0))
        land_acres = float(data.get("land_acres", 0) or 0)
        if quantity <= 0:
            raise ValueError("Quantity must be greater than zero.")
    except (ValueError, TypeError) as exc:
        return jsonify({"error": f"Invalid booking details: {exc}"}), 400

    farmer_name = str(data.get("farmer_name") or g.user["name"]).strip()
    farmer_phone = normalize_phone(data.get("farmer_phone") or g.user["phone"])
    village_id = data.get("village_id") or g.user["village_id"]

    if len(farmer_name) < 2:
        return jsonify({"error": "Farmer name is required."}), 400
    if len(farmer_phone) != 10:
        return jsonify({"error": "Valid 10-digit mobile number is required."}), 400
    if not village_id:
        return jsonify({"error": "Please select your village."}), 400

    service = db.execute("SELECT * FROM service_types WHERE code = ?", (service_code,)).fetchone()
    if not service:
        return jsonify({"error": "Invalid machine service selected."}), 400

    village = db.execute("SELECT * FROM villages WHERE id = ?", (int(village_id),)).fetchone()
    if not village:
        return jsonify({"error": "Invalid village selected."}), 400

    if service["pricing_unit"] == "acre" and land_acres <= 0:
        land_acres = quantity
    if land_acres <= 0:
        land_acres = 1.0

    # Admin can book on behalf of a specific customer account
    customer_id = g.user["id"]
    if g.user["role"] == "admin" and data.get("customer_id"):
        cust_row = db.execute("SELECT id FROM users WHERE id = ?", (int(data["customer_id"]),)).fetchone()
        if cust_row:
            customer_id = cust_row["id"]

    # Atomic check-and-insert to prevent double booking of machine, tractor, or operator
    try:
        db.execute("BEGIN IMMEDIATE")
        check = check_slot_options(
            db,
            service_row=service,
            booking_date=booking_date,
            start_time=start_time,
            quantity=quantity,
            requested_hours=float(req_hours) if req_hours else None,
            preferred_machine_id=int(pref_machine_id) if pref_machine_id else None,
            preferred_tool_category=tool_category,
            preferred_operator_id=int(pref_operator_id) if pref_operator_id else None,
        )
        if not check["available"]:
            db.rollback()
            return jsonify({"error": check["reason"], "availability": check}), 409

        selected_machine = check["selected_machine"]
        selected_tractor = check["selected_tractor"]
        selected_operator = check["selected_operator"]
        pricing = check["pricing"]
        season = determine_season(booking_date)
        booking_code = generate_booking_code(db, booking_date)

        # Payment status if customer completes UPI payment during booking
        paid_amount = 0.0
        payment_status = "unpaid"
        if payment_method == "UPI" and pay_now:
            paid_amount = pricing["total_amount"]
            payment_status = "paid"
            if not upi_ref:
                upi_ref = f"UPI{datetime.now().strftime('%y%m%d%H%M%S')}"

        unit = pricing["billing_unit"]
        hours_logged = quantity if unit == "hour" else (check["duration_hours"] if unit == "acre" else 0.0)
        acres_logged = quantity if unit == "acre" else land_acres
        days_logged = quantity if unit == "day" else 0.0
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cur = db.execute(
            """
            INSERT INTO bookings (
                booking_code, customer_id, farmer_name, farmer_phone, village_id,
                crop, season, land_acres, service_type_id, machine_id,
                coupled_tractor_id, operator_id, booking_date, end_date,
                start_time, end_time, duration_hours, billing_unit, quantity,
                hours_logged, acres_logged, days_logged, rate, subtotal,
                deposit_amount, total_amount, payment_method, payment_status,
                paid_amount, upi_ref, status, field_notes, sms_sent_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, ?)
            """,
            (
                booking_code,
                customer_id,
                farmer_name,
                farmer_phone,
                village["id"],
                crop,
                season,
                land_acres,
                service["id"],
                selected_machine["id"],
                selected_tractor["id"] if selected_tractor else None,
                selected_operator["id"] if selected_operator else None,
                booking_date,
                check["end_date"],
                check["start_time"],
                check["end_time"],
                check["duration_hours"],
                unit,
                quantity,
                hours_logged,
                acres_logged,
                days_logged,
                pricing["rate"],
                pricing["subtotal"],
                pricing["deposit_amount"],
                pricing["total_amount"],
                payment_method,
                payment_status,
                paid_amount,
                upi_ref,
                field_notes,
                now_str,
            ),
        )
        booking_id = cur.lastrowid

        if paid_amount > 0:
            db.execute(
                """
                INSERT INTO payments (booking_id, customer_id, amount, method, reference, note, recorded_by)
                VALUES (?, ?, ?, 'UPI', ?, 'Paid during booking', ?)
                """,
                (booking_id, customer_id, paid_amount, upi_ref, g.user["id"]),
            )

        full_booking = fetch_full_booking(db, booking_id)
        hindi_msg = build_booking_confirmation_hindi(full_booking)
        sms_record = dispatch_hindi_sms(
            db,
            phone=farmer_phone,
            name=farmer_name,
            message_hindi=hindi_msg,
            message_type="booking_confirmation",
            booking_id=booking_id,
            recipient_user_id=customer_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    full_booking["upi_link"] = make_upi_link(full_booking["due_amount"] or full_booking["total_amount"], f"Dharti {booking_code}")
    return jsonify({
        "booking": full_booking,
        "sms": sms_record,
        "message": "Booking confirmed! Simple Hindi confirmation SMS sent to your phone.",
    }), 201


@app.patch("/api/bookings/<int:booking_id>")
@roles_required("admin")
def api_update_booking(booking_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    existing = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Booking not found."}), 404

    updates = []
    params = []

    if "status" in data and data["status"] in ("confirmed", "in_progress", "completed", "cancelled"):
        updates.append("status = ?")
        params.append(data["status"])

    if "operator_id" in data:
        op_id = int(data["operator_id"]) if data["operator_id"] else None
        if op_id:
            # Verify operator isn't already busy on that slot
            conflict = db.execute(
                """
                SELECT booking_code FROM bookings
                WHERE id != ? AND status != 'cancelled' AND operator_id = ?
                  AND booking_date = ? AND start_time < ? AND end_time > ?
                """,
                (booking_id, op_id, existing["booking_date"], existing["end_time"], existing["start_time"]),
            ).fetchone()
            if conflict:
                return jsonify({"error": f"That operator is already assigned to {conflict['booking_code']} during this slot."}), 409
        updates.append("operator_id = ?")
        params.append(op_id)

    if "machine_id" in data and data["machine_id"]:
        m_id = int(data["machine_id"])
        conflict = db.execute(
            """
            SELECT booking_code FROM bookings
            WHERE id != ? AND status != 'cancelled'
              AND (machine_id = ? OR coupled_tractor_id = ?)
              AND booking_date <= ? AND end_date >= ?
              AND start_time < ? AND end_time > ?
            """,
            (booking_id, m_id, m_id, existing["end_date"], existing["booking_date"], existing["end_time"], existing["start_time"]),
        ).fetchone()
        if conflict:
            return jsonify({"error": f"That machine is already booked by {conflict['booking_code']} during this slot."}), 409
        updates.append("machine_id = ?")
        params.append(m_id)

    if "quantity" in data and data["quantity"] is not None:
        qty = float(data["quantity"])
        if qty > 0:
            subtotal = round(qty * float(existing["rate"]), 2)
            total = round(subtotal + float(existing["deposit_amount"]), 2)
            paid = float(existing["paid_amount"])
            p_status = "paid" if paid >= total - 0.01 else ("partial" if paid > 0 else "unpaid")
            updates.extend(["quantity = ?", "subtotal = ?", "total_amount = ?", "payment_status = ?"])
            params.extend([qty, subtotal, total, p_status])
            if existing["billing_unit"] == "hour":
                updates.append("hours_logged = ?")
                params.append(qty)
            elif existing["billing_unit"] == "acre":
                updates.append("acres_logged = ?")
                params.append(qty)
            elif existing["billing_unit"] == "day":
                updates.append("days_logged = ?")
                params.append(qty)

    if "hours_logged" in data and data["hours_logged"] is not None:
        updates.append("hours_logged = ?")
        params.append(max(0.0, float(data["hours_logged"])))
    if "acres_logged" in data and data["acres_logged"] is not None:
        updates.append("acres_logged = ?")
        params.append(max(0.0, float(data["acres_logged"])))
    if "field_notes" in data:
        updates.append("field_notes = ?")
        params.append(str(data["field_notes"]))

    if not updates:
        return jsonify({"error": "No valid fields provided to update."}), 400

    updates.append("updated_at = datetime('now', 'localtime')")
    params.append(booking_id)
    db.execute(f"UPDATE bookings SET {', '.join(updates)} WHERE id = ?", params)
    db.commit()
    return jsonify({"booking": fetch_full_booking(db, booking_id)})


@app.post("/api/bookings/<int:booking_id>/cancel")
@login_required
def api_cancel_booking(booking_id: int):
    db = get_db()
    existing = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Booking not found."}), 404
    if g.user["role"] == "customer" and existing["customer_id"] != g.user["id"]:
        return jsonify({"error": "You can only cancel your own bookings."}), 403
    if existing["status"] == "completed":
        return jsonify({"error": "Completed bookings cannot be cancelled."}), 400

    db.execute(
        "UPDATE bookings SET status = 'cancelled', updated_at = datetime('now', 'localtime') WHERE id = ?",
        (booking_id,),
    )
    db.commit()
    return jsonify({"booking": fetch_full_booking(db, booking_id)})


# ---------------------------------------------------------------------------
# Billing, Payments & Reminders API
# ---------------------------------------------------------------------------

@app.get("/api/bills/<int:customer_id>")
@login_required
def api_customer_bill(customer_id: int):
    if g.user["role"] == "customer" and g.user["id"] != customer_id:
        return jsonify({"error": "Access denied."}), 403

    db = get_db()
    cust = db.execute(
        """
        SELECT u.id, u.name, u.phone, u.role, v.name AS village_name, v.tehsil
        FROM users u
        LEFT JOIN villages v ON v.id = u.village_id
        WHERE u.id = ?
        """,
        (customer_id,),
    ).fetchone()
    if not cust:
        return jsonify({"error": "Farmer account not found."}), 404

    rows = db.execute(
        """
        SELECT b.*,
               st.code AS service_code, st.name_en AS service_name_en, st.name_hi AS service_name_hi,
               m.unit_code, m.name AS machine_name,
               tr.unit_code AS coupled_tractor_code,
               op.name AS operator_name, op.phone AS operator_phone,
               v.name AS village_name
        FROM bookings b
        JOIN service_types st ON st.id = b.service_type_id
        JOIN machines m ON m.id = b.machine_id
        JOIN villages v ON v.id = b.village_id
        LEFT JOIN machines tr ON tr.id = b.coupled_tractor_id
        LEFT JOIN operators op ON op.id = b.operator_id
        WHERE b.customer_id = ? AND b.status != 'cancelled'
        ORDER BY b.booking_date DESC, b.start_time DESC
        """,
        (customer_id,),
    ).fetchall()

    items = []
    total_billed = 0.0
    total_paid = 0.0
    total_deposit = 0.0
    total_acres = 0.0
    total_hours = 0.0
    total_days = 0.0
    unpaid_count = 0
    total_reminders = 0
    last_reminder = None

    for r in rows:
        d = dict(r)
        due = round(max(0.0, float(d["total_amount"]) - float(d["paid_amount"])), 2)
        d["due_amount"] = due
        d["upi_link"] = make_upi_link(due, f"Dharti {d['booking_code']}") if due > 0 else ""
        items.append(d)

        total_billed += float(d["total_amount"])
        total_paid += float(d["paid_amount"])
        total_deposit += float(d["deposit_amount"])
        total_acres += float(d["acres_logged"] or 0)
        total_hours += float(d["hours_logged"] or 0)
        total_days += float(d["days_logged"] or 0)
        if due > 0.01:
            unpaid_count += 1
        total_reminders += int(d["reminder_count"] or 0)
        if d["last_reminder_at"] and (not last_reminder or d["last_reminder_at"] > last_reminder):
            last_reminder = d["last_reminder_at"]

    balance_due = round(max(0.0, total_billed - total_paid), 2)
    payments = [
        dict(p) for p in db.execute(
            """
            SELECT p.*, b.booking_code
            FROM payments p
            JOIN bookings b ON b.id = p.booking_id
            WHERE p.customer_id = ?
            ORDER BY p.created_at DESC
            """,
            (customer_id,),
        ).fetchall()
    ]

    reminder_banner = None
    if balance_due > 0.01:
        reminder_banner = {
            "active": True,
            "due_amount": balance_due,
            "unpaid_count": unpaid_count,
            "reminder_count": total_reminders,
            "last_reminder_at": last_reminder,
            "message_en": f"Payment Reminder: ₹{balance_due:,.0f} is pending across {unpaid_count} job(s). Pay via UPI ({DHARTI_UPI_ID}) or cash.",
            "message_hi": build_payment_reminder_hindi(cust["name"], balance_due, unpaid_count, DHARTI_UPI_ID),
        }

    return jsonify({
        "customer": dict(cust),
        "upi_id": DHARTI_UPI_ID,
        "upi_link": make_upi_link(balance_due, f"Dharti Bill {cust['phone']}") if balance_due > 0 else "",
        "summary": {
            "job_count": len(items),
            "unpaid_count": unpaid_count,
            "total_acres": round(total_acres, 2),
            "total_hours": round(total_hours, 2),
            "total_days": round(total_days, 2),
            "total_deposit": round(total_deposit, 2),
            "total_billed": round(total_billed, 2),
            "total_paid": round(total_paid, 2),
            "balance_due": balance_due,
        },
        "reminder": reminder_banner,
        "items": items,
        "payments": payments,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })


@app.post("/api/bookings/<int:booking_id>/pay")
@login_required
def api_pay_booking(booking_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    b = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not b:
        return jsonify({"error": "Booking not found."}), 404

    if g.user["role"] == "customer" and b["customer_id"] != g.user["id"]:
        return jsonify({"error": "Access denied."}), 403

    due = round(max(0.0, float(b["total_amount"]) - float(b["paid_amount"])), 2)
    if due <= 0.01:
        return jsonify({"error": "This booking is already fully paid."}), 400

    method = str(data.get("method", "UPI")).upper().strip()
    if method not in ("UPI", "COD"):
        return jsonify({"error": "Payment method must be UPI or COD."}), 400
    if g.user["role"] == "customer" and method != "UPI":
        return jsonify({"error": "Customers can pay pending bills online via UPI. For cash (COD), our admin will mark it received."}), 400

    try:
        amount = float(data.get("amount", due))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid payment amount."}), 400
    if amount <= 0:
        return jsonify({"error": "Amount must be greater than zero."}), 400
    amount = min(amount, due)

    reference = str(data.get("reference", "")).strip()
    if method == "UPI" and not reference:
        reference = f"UPI{datetime.now().strftime('%y%m%d%H%M%S')}"
    note = str(data.get("note", "")).strip() or ("Online UPI payment" if method == "UPI" else "Cash received")

    new_paid = round(float(b["paid_amount"]) + amount, 2)
    new_remaining = round(max(0.0, float(b["total_amount"]) - new_paid), 2)
    new_status = "paid" if new_remaining <= 0.01 else "partial"

    db.execute(
        """
        INSERT INTO payments (booking_id, customer_id, amount, method, reference, note, recorded_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (booking_id, b["customer_id"], amount, method, reference, note, g.user["id"]),
    )
    db.execute(
        """
        UPDATE bookings
        SET paid_amount = ?, payment_status = ?, payment_method = ?,
            upi_ref = CASE WHEN ? != '' THEN ? ELSE upi_ref END,
            updated_at = datetime('now', 'localtime')
        WHERE id = ?
        """,
        (new_paid, new_status, method, reference if method == "UPI" else "", reference, booking_id),
    )

    msg_hi = build_payment_receipt_hindi(b["farmer_name"], b["booking_code"], amount, new_remaining, method)
    sms_rec = dispatch_hindi_sms(
        db,
        phone=b["farmer_phone"],
        name=b["farmer_name"],
        message_hindi=msg_hi,
        message_type="payment_receipt",
        booking_id=booking_id,
        recipient_user_id=b["customer_id"],
    )
    db.commit()

    return jsonify({
        "booking": fetch_full_booking(db, booking_id),
        "sms": sms_rec,
        "message": f"₹{amount:,.0f} recorded ({method}). Hindi receipt SMS sent.",
    })


@app.post("/api/reminders/send")
@roles_required("admin", "owner")
def api_send_reminders():
    data = request.get_json(silent=True) or {}
    customer_id = data.get("customer_id")
    village_id = data.get("village_id")

    db = get_db()
    params = []
    extra = ""
    if customer_id:
        extra = " AND b.customer_id = ?"
        params.append(int(customer_id))
    elif village_id:
        extra = " AND b.village_id = ?"
        params.append(int(village_id))

    rows = db.execute(
        f"""
        SELECT b.customer_id, b.farmer_name, b.farmer_phone,
               COUNT(*) AS unpaid_count,
               SUM(b.total_amount - b.paid_amount) AS due_amount,
               GROUP_CONCAT(b.id) AS booking_ids
        FROM bookings b
        WHERE b.status != 'cancelled' AND (b.total_amount - b.paid_amount) > 0.01 {extra}
        GROUP BY b.customer_id
        """,
        params,
    ).fetchall()

    if not rows:
        return jsonify({"error": "No pending dues found matching the selection."}), 404

    sent_list = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for r in rows:
        msg_hi = build_payment_reminder_hindi(r["farmer_name"], float(r["due_amount"]), int(r["unpaid_count"]), DHARTI_UPI_ID)
        first_bid = int(str(r["booking_ids"]).split(",")[0])
        sms_rec = dispatch_hindi_sms(
            db,
            phone=r["farmer_phone"],
            name=r["farmer_name"],
            message_hindi=msg_hi,
            message_type="payment_reminder",
            booking_id=first_bid,
            recipient_user_id=r["customer_id"],
        )
        b_ids = [int(x) for x in str(r["booking_ids"]).split(",") if x]
        placeholders = ",".join("?" for _ in b_ids)
        db.execute(
            f"""
            UPDATE bookings
            SET reminder_count = reminder_count + 1, last_reminder_at = ?
            WHERE id IN ({placeholders})
            """,
            [now_str, *b_ids],
        )
        sent_list.append({
            "customer_id": r["customer_id"],
            "farmer_name": r["farmer_name"],
            "phone": r["farmer_phone"],
            "due_amount": round(float(r["due_amount"]), 2),
            "sms": sms_rec,
        })

    db.commit()
    return jsonify({
        "sent_count": len(sent_list),
        "reminders": sent_list,
        "message": f"Sent {len(sent_list)} Hindi payment reminder SMS message(s).",
    })


# ---------------------------------------------------------------------------
# Admin Resource Management API
# ---------------------------------------------------------------------------

@app.get("/api/machines")
@roles_required("admin", "owner")
def api_list_machines():
    db = get_db()
    today = date.today().isoformat()
    rows = db.execute(
        """
        SELECT m.*,
               (SELECT COUNT(*) FROM bookings b
                WHERE (b.machine_id = m.id OR b.coupled_tractor_id = m.id)
                  AND b.booking_date = ? AND b.status != 'cancelled') AS jobs_today
        FROM machines m
        ORDER BY m.category, m.unit_code
        """,
        (today,),
    ).fetchall()
    return jsonify({"machines": [dict(r) for r in rows]})


@app.post("/api/machines")
@roles_required("admin")
def api_add_machine():
    data = request.get_json(silent=True) or {}
    unit_code = str(data.get("unit_code", "")).strip().upper()
    name = str(data.get("name", "")).strip()
    category = str(data.get("category", "")).strip()
    if not unit_code or not name or category not in (
        "tractor", "seed_drill", "combine_harvester", "straw_reaper", "battery_sprayer", "water_pump"
    ):
        return jsonify({"error": "Valid unit code, name, and category are required."}), 400
    db = get_db()
    if db.execute("SELECT 1 FROM machines WHERE unit_code = ?", (unit_code,)).fetchone():
        return jsonify({"error": f"Machine code {unit_code} already exists."}), 409
    cur = db.execute(
        """
        INSERT INTO machines (unit_code, name, category, brand_model, deposit_amount, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            unit_code, name, category,
            str(data.get("brand_model", "")).strip(),
            float(data.get("deposit_amount", 0) or 0),
            data.get("status", "active"),
            str(data.get("notes", "")).strip(),
        ),
    )
    db.commit()
    row = db.execute("SELECT * FROM machines WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"machine": dict(row)}), 201


@app.patch("/api/machines/<int:machine_id>")
@roles_required("admin")
def api_update_machine(machine_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    m = db.execute("SELECT * FROM machines WHERE id = ?", (machine_id,)).fetchone()
    if not m:
        return jsonify({"error": "Machine not found."}), 404
    updates, params = [], []
    if "status" in data and data["status"] in ("active", "maintenance", "retired"):
        updates.append("status = ?")
        params.append(data["status"])
    if "notes" in data:
        updates.append("notes = ?")
        params.append(str(data["notes"]))
    if "deposit_amount" in data:
        updates.append("deposit_amount = ?")
        params.append(max(0.0, float(data["deposit_amount"])))
    if not updates:
        return jsonify({"error": "No valid updates supplied."}), 400
    params.append(machine_id)
    db.execute(f"UPDATE machines SET {', '.join(updates)} WHERE id = ?", params)
    db.commit()
    row = db.execute("SELECT * FROM machines WHERE id = ?", (machine_id,)).fetchone()
    return jsonify({"machine": dict(row)})


@app.get("/api/operators")
@roles_required("admin", "owner")
def api_list_operators():
    db = get_db()
    target_date = request.args.get("date") or date.today().isoformat()
    ops = db.execute(
        """
        SELECT op.*, v.name AS village_name
        FROM operators op
        LEFT JOIN villages v ON v.id = op.village_id
        ORDER BY op.code
        """
    ).fetchall()
    result = []
    for op in ops:
        d = dict(op)
        jobs = [
            dict(j) for j in db.execute(
                """
                SELECT b.booking_code, b.start_time, b.end_time, b.status,
                       m.unit_code, v.name AS village_name, st.name_en AS service_name_en
                FROM bookings b
                JOIN machines m ON m.id = b.machine_id
                JOIN villages v ON v.id = b.village_id
                JOIN service_types st ON st.id = b.service_type_id
                WHERE b.operator_id = ? AND b.booking_date = ? AND b.status != 'cancelled'
                ORDER BY b.start_time
                """,
                (op["id"], target_date),
            ).fetchall()
        ]
        d["jobs_on_date"] = jobs
        d["booked_hours"] = round(sum(
            max(0.0, (time_to_minutes(j["end_time"]) - time_to_minutes(j["start_time"])) / 60.0)
            for j in jobs
        ), 1)
        result.append(d)
    return jsonify({"date": target_date, "operators": result})


@app.patch("/api/operators/<int:op_id>")
@roles_required("admin")
def api_update_operator(op_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    if not db.execute("SELECT 1 FROM operators WHERE id = ?", (op_id,)).fetchone():
        return jsonify({"error": "Operator not found."}), 404
    updates, params = [], []
    if "status" in data and data["status"] in ("active", "on_leave", "inactive"):
        updates.append("status = ?")
        params.append(data["status"])
    if "shift_start" in data:
        updates.append("shift_start = ?")
        params.append(data["shift_start"])
    if "shift_end" in data:
        updates.append("shift_end = ?")
        params.append(data["shift_end"])
    if "skills" in data:
        updates.append("skills = ?")
        params.append(str(data["skills"]))
    if "daily_wage" in data:
        updates.append("daily_wage = ?")
        params.append(max(0.0, float(data["daily_wage"])))
    if not updates:
        return jsonify({"error": "No valid updates provided."}), 400
    params.append(op_id)
    db.execute(f"UPDATE operators SET {', '.join(updates)} WHERE id = ?", params)
    db.commit()
    row = db.execute("SELECT * FROM operators WHERE id = ?", (op_id,)).fetchone()
    return jsonify({"operator": dict(row)})


@app.get("/api/expenses")
@roles_required("admin", "owner")
def api_list_expenses():
    db = get_db()
    rows = db.execute(
        """
        SELECT e.*, m.unit_code, m.name AS machine_name, m.category AS machine_category
        FROM expenses e
        LEFT JOIN machines m ON m.id = e.machine_id
        ORDER BY e.expense_date DESC, e.id DESC
        LIMIT 200
        """
    ).fetchall()
    return jsonify({"expenses": [dict(r) for r in rows]})


@app.post("/api/expenses")
@roles_required("admin")
def api_add_expense():
    data = request.get_json(silent=True) or {}
    expense_date = str(data.get("expense_date") or date.today().isoformat()).strip()
    category = str(data.get("category", "diesel")).strip()
    if category not in ("diesel", "repair", "maintenance", "operator_wage", "oil_filter", "transport", "other"):
        return jsonify({"error": "Invalid expense category."}), 400
    try:
        amount = float(data.get("amount", 0))
        if amount <= 0:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "Expense amount must be greater than zero."}), 400

    machine_id = int(data["machine_id"]) if data.get("machine_id") else None
    season = determine_season(expense_date)
    db = get_db()
    cur = db.execute(
        """
        INSERT INTO expenses (machine_id, expense_date, season, category, amount, description, recorded_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (machine_id, expense_date, season, category, amount, str(data.get("description", "")).strip(), g.user["id"]),
    )
    db.commit()
    row = db.execute(
        """
        SELECT e.*, m.unit_code, m.name AS machine_name
        FROM expenses e LEFT JOIN machines m ON m.id = e.machine_id
        WHERE e.id = ?
        """,
        (cur.lastrowid,),
    ).fetchone()
    return jsonify({"expense": dict(row)}), 201


@app.delete("/api/expenses/<int:expense_id>")
@roles_required("admin")
def api_delete_expense(expense_id: int):
    db = get_db()
    db.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    db.commit()
    return jsonify({"ok": True})


@app.get("/api/customers")
@roles_required("admin", "owner")
def api_list_customers():
    db = get_db()
    rows = db.execute(
        """
        SELECT u.id, u.name, u.phone, u.created_at,
               v.id AS village_id, v.name AS village_name,
               COUNT(CASE WHEN b.status != 'cancelled' THEN 1 END) AS job_count,
               COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN b.total_amount ELSE 0 END), 0) AS total_billed,
               COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN b.paid_amount ELSE 0 END), 0) AS total_paid,
               COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN MAX(0, b.total_amount - b.paid_amount) ELSE 0 END), 0) AS balance_due,
               COALESCE(SUM(CASE WHEN b.status != 'cancelled' AND b.total_amount - b.paid_amount > 0.01 THEN b.reminder_count ELSE 0 END), 0) AS reminders_sent
        FROM users u
        LEFT JOIN villages v ON v.id = u.village_id
        LEFT JOIN bookings b ON b.customer_id = u.id
        WHERE u.role = 'customer'
        GROUP BY u.id
        ORDER BY balance_due DESC, u.name ASC
        """
    ).fetchall()
    return jsonify({"customers": [dict(r) for r in rows]})


@app.get("/api/villages")
def api_list_villages():
    db = get_db()
    rows = db.execute(
        """
        SELECT v.*,
               COUNT(DISTINCT u.id) AS registered_customers,
               COUNT(CASE WHEN b.status != 'cancelled' THEN 1 END) AS total_jobs,
               COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN b.total_amount ELSE 0 END), 0) AS total_billed,
               COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN MAX(0, b.total_amount - b.paid_amount) ELSE 0 END), 0) AS balance_due
        FROM villages v
        LEFT JOIN users u ON u.village_id = v.id AND u.role = 'customer'
        LEFT JOIN bookings b ON b.village_id = v.id
        GROUP BY v.id
        ORDER BY balance_due DESC, v.name ASC
        """
    ).fetchall()
    return jsonify({"villages": [dict(r) for r in rows]})


@app.get("/api/sms")
@login_required
def api_list_sms():
    db = get_db()
    if g.user["role"] == "customer":
        rows = db.execute(
            "SELECT * FROM sms_messages WHERE recipient_user_id = ? OR recipient_phone = ? ORDER BY created_at DESC, id DESC LIMIT 100",
            (g.user["id"], g.user["phone"]),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM sms_messages ORDER BY created_at DESC, id DESC LIMIT 150"
        ).fetchall()
    return jsonify({"messages": [dict(r) for r in rows], "gateway": sms_gateway_mode()})


# ---------------------------------------------------------------------------
# Owner Analytics & Export API
# ---------------------------------------------------------------------------

def _build_owner_summary(db, period: str, season_filter: str) -> dict:
    start_date, end_date, label = period_date_bounds(period)
    if period == "today":
        days_in_period = 1
    elif period == "week":
        days_in_period = 7
    else:
        s_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
        e_dt = min(date.today(), datetime.strptime(end_date, "%Y-%m-%d").date())
        days_in_period = max(1, (e_dt - s_dt).days + 1)

    b_clauses = ["b.status != 'cancelled'", "b.booking_date >= ?", "b.booking_date <= ?"]
    b_params = [start_date, end_date]
    e_clauses = ["e.expense_date >= ?", "e.expense_date <= ?"]
    e_params = [start_date, end_date]

    if season_filter and season_filter != "all":
        b_clauses.append("b.season = ?")
        b_params.append(season_filter)
        e_clauses.append("e.season = ?")
        e_params.append(season_filter)

    b_where = " AND ".join(b_clauses)
    e_where = " AND ".join(e_clauses)

    # KPI totals
    kpi_row = db.execute(
        f"""
        SELECT
            COUNT(*) AS total_bookings,
            COALESCE(SUM(b.total_amount), 0) AS total_billed,
            COALESCE(SUM(b.subtotal), 0) AS total_rental_income,
            COALESCE(SUM(b.paid_amount), 0) AS total_collected,
            COALESCE(SUM(MAX(0, b.total_amount - b.paid_amount)), 0) AS period_due,
            COALESCE(SUM(b.acres_logged), 0) AS total_acres,
            COALESCE(SUM(b.duration_hours), 0) AS total_machine_hours
        FROM bookings b
        WHERE {b_where}
        """,
        b_params,
    ).fetchone()

    exp_total = db.execute(
        f"SELECT COALESCE(SUM(e.amount), 0) AS total_expenses FROM expenses e WHERE {e_where}",
        e_params,
    ).fetchone()["total_expenses"]

    # Overall dues across all unpaid jobs (for village money owed)
    all_dues_total = db.execute(
        """
        SELECT COALESCE(SUM(MAX(0, total_amount - paid_amount)), 0) AS owed
        FROM bookings WHERE status != 'cancelled'
        """
    ).fetchone()["owed"]

    # Per-machine income, running cost & utilization
    machines = db.execute("SELECT * FROM machines WHERE status != 'retired' ORDER BY category, unit_code").fetchall()
    capacity_hours_per_machine = max(1, days_in_period * (WORK_END_HOUR - WORK_START_HOUR))

    machine_stats = []
    for m in machines:
        rev_row = db.execute(
            f"""
            SELECT
                COUNT(*) AS jobs,
                COALESCE(SUM(b.subtotal), 0) AS rental_income,
                COALESCE(SUM(b.total_amount), 0) AS total_billed,
                COALESCE(SUM(b.paid_amount), 0) AS collected,
                COALESCE(SUM(b.duration_hours), 0) AS booked_hours,
                COALESCE(SUM(b.acres_logged), 0) AS acres,
                COALESCE(SUM(b.days_logged), 0) AS days
            FROM bookings b
            WHERE {b_where} AND b.machine_id = ?
            """,
            [*b_params, m["id"]],
        ).fetchone()

        # Also count coupled tractor hours (when a tractor pulled a seed drill / straw reaper)
        coupled_hrs = 0.0
        if m["category"] == "tractor":
            coupled_row = db.execute(
                f"""
                SELECT COUNT(*) AS jobs, COALESCE(SUM(b.duration_hours), 0) AS hrs
                FROM bookings b
                WHERE {b_where} AND b.coupled_tractor_id = ?
                """,
                [*b_params, m["id"]],
            ).fetchone()
            coupled_hrs = float(coupled_row["hrs"] or 0)

        cost_row = db.execute(
            f"SELECT COALESCE(SUM(e.amount), 0) AS cost FROM expenses e WHERE {e_where} AND e.machine_id = ?",
            [*e_params, m["id"]],
        ).fetchone()

        income = round(float(rev_row["rental_income"] or 0), 2)
        cost = round(float(cost_row["cost"] or 0), 2)
        profit = round(income - cost, 2)
        total_hrs = round(float(rev_row["booked_hours"] or 0) + coupled_hrs, 1)
        util_pct = round(min(100.0, (total_hrs / capacity_hours_per_machine) * 100.0), 1)

        machine_stats.append({
            "id": m["id"],
            "unit_code": m["unit_code"],
            "name": m["name"],
            "category": m["category"],
            "status": m["status"],
            "jobs": int(rev_row["jobs"] or 0),
            "income": income,
            "collected": round(float(rev_row["collected"] or 0), 2),
            "running_cost": cost,
            "net_profit": profit,
            "booked_hours": total_hrs,
            "coupled_hours": round(coupled_hrs, 1),
            "capacity_hours": capacity_hours_per_machine,
            "utilization_pct": util_pct,
            "acres": round(float(rev_row["acres"] or 0), 1),
            "days": round(float(rev_row["days"] or 0), 1),
        })

    # Category roll-up for clean visual comparison
    cat_map = {}
    for ms in machine_stats:
        c = ms["category"]
        if c not in cat_map:
            cat_map[c] = {"category": c, "units": 0, "jobs": 0, "income": 0.0, "running_cost": 0.0, "net_profit": 0.0, "booked_hours": 0.0, "capacity_hours": 0.0}
        cat_map[c]["units"] += 1
        cat_map[c]["jobs"] += ms["jobs"]
        cat_map[c]["income"] = round(cat_map[c]["income"] + ms["income"], 2)
        cat_map[c]["running_cost"] = round(cat_map[c]["running_cost"] + ms["running_cost"], 2)
        cat_map[c]["net_profit"] = round(cat_map[c]["net_profit"] + ms["net_profit"], 2)
        cat_map[c]["booked_hours"] = round(cat_map[c]["booked_hours"] + ms["booked_hours"], 1)
        cat_map[c]["capacity_hours"] += ms["capacity_hours"]
    category_stats = []
    for c in cat_map.values():
        c["utilization_pct"] = round(min(100.0, (c["booked_hours"] / max(1.0, c["capacity_hours"])) * 100.0), 1)
        category_stats.append(c)

    # Money owed by village (all outstanding dues so owner never misses old unpaid accounts!)
    village_dues = [
        dict(r) for r in db.execute(
            """
            SELECT
                v.id AS village_id,
                v.name AS village_name,
                v.tehsil,
                COUNT(DISTINCT CASE WHEN b.total_amount - b.paid_amount > 0.01 THEN b.customer_id END) AS unpaid_farmers,
                COUNT(CASE WHEN b.total_amount - b.paid_amount > 0.01 THEN 1 END) AS unpaid_jobs,
                COALESCE(SUM(b.total_amount), 0) AS total_billed,
                COALESCE(SUM(b.paid_amount), 0) AS total_paid,
                COALESCE(SUM(MAX(0, b.total_amount - b.paid_amount)), 0) AS amount_owed,
                MIN(CASE WHEN b.total_amount - b.paid_amount > 0.01 THEN b.booking_date END) AS oldest_due_date
            FROM bookings b
            JOIN villages v ON v.id = b.village_id
            WHERE b.status != 'cancelled'
            GROUP BY v.id
            HAVING amount_owed > 0.01
            ORDER BY amount_owed DESC
            """
        ).fetchall()
    ]

    # Expenses by category
    expense_breakdown = [
        dict(r) for r in db.execute(
            f"""
            SELECT e.category, COALESCE(SUM(e.amount), 0) AS amount
            FROM expenses e WHERE {e_where}
            GROUP BY e.category ORDER BY amount DESC
            """,
            e_params,
        ).fetchall()
    ]

    avg_util = round(
        sum(ms["booked_hours"] for ms in machine_stats) / max(1, sum(ms["capacity_hours"] for ms in machine_stats)) * 100.0,
        1,
    )
    total_income = round(float(kpi_row["total_rental_income"] or 0), 2)
    total_cost = round(float(exp_total or 0), 2)
    net_profit = round(total_income - total_cost, 2)

    top_villages_en = ", ".join(f"{vd['village_name']} (₹{int(vd['amount_owed']):,})" for vd in village_dues[:3]) or "None"
    top_villages_hi = ", ".join(f"{vd['village_name']} (₹{int(vd['amount_owed']):,})" for vd in village_dues[:3]) or "कोई नहीं"

    share_text_en = (
        f"Dharti Agri Rentals — {label}\n"
        f"Jobs: {kpi_row['total_bookings']} | Fleet Busy: {avg_util}%\n"
        f"Rental Income: ₹{int(total_income):,}\n"
        f"Collected: ₹{int(kpi_row['total_collected']):,}\n"
        f"Running Cost: ₹{int(total_cost):,}\n"
        f"Net Profit: ₹{int(net_profit):,}\n"
        f"Total Money Owed (All Villages): ₹{int(all_dues_total):,}\n"
        f"Top Dues: {top_villages_en}"
    )
    share_text_hi = (
        f"धरती एग्री रेंटल्स — {label}\n"
        f"कुल काम: {kpi_row['total_bookings']} | मशीन उपयोग: {avg_util}%\n"
        f"किराया आय: ₹{int(total_income):,}\n"
        f"प्राप्त राशि: ₹{int(kpi_row['total_collected']):,}\n"
        f"खर्च (डीजल/मरम्मत/वेतन): ₹{int(total_cost):,}\n"
        f"शुद्ध लाभ: ₹{int(net_profit):,}\n"
        f"कुल बकाया (सभी गाँव): ₹{int(all_dues_total):,}\n"
        f"प्रमुख बकाया गाँव: {top_villages_hi}"
    )

    return {
        "period": period,
        "period_label": label,
        "date_range": {"start": start_date, "end": end_date, "days": days_in_period},
        "season_filter": season_filter,
        "kpis": {
            "total_bookings": int(kpi_row["total_bookings"] or 0),
            "total_billed": round(float(kpi_row["total_billed"] or 0), 2),
            "total_rental_income": total_income,
            "total_collected": round(float(kpi_row["total_collected"] or 0), 2),
            "period_due": round(float(kpi_row["period_due"] or 0), 2),
            "total_running_cost": total_cost,
            "net_profit": net_profit,
            "total_owed_all_villages": round(float(all_dues_total or 0), 2),
            "avg_utilization_pct": avg_util,
            "total_acres": round(float(kpi_row["total_acres"] or 0), 1),
            "total_machine_hours": round(float(kpi_row["total_machine_hours"] or 0), 1),
        },
        "machines": machine_stats,
        "categories": category_stats,
        "village_dues": village_dues,
        "expense_breakdown": expense_breakdown,
        "share": {
            "text_en": share_text_en,
            "text_hi": share_text_hi,
            "whatsapp_en": f"https://wa.me/?text={urllib.parse.quote(share_text_en)}",
            "whatsapp_hi": f"https://wa.me/?text={urllib.parse.quote(share_text_hi)}",
        },
    }


@app.get("/api/owner/summary")
@roles_required("owner", "admin")
def api_owner_summary():
    period = request.args.get("period", "season").lower()
    if period not in ("today", "week", "season"):
        period = "season"
    season_filter = request.args.get("season", "all")
    summary = _build_owner_summary(get_db(), period, season_filter)
    return jsonify(summary)


@app.get("/api/owner/export.csv")
@roles_required("owner", "admin")
def api_owner_export_csv():
    period = request.args.get("period", "season").lower()
    if period not in ("today", "week", "season"):
        period = "season"
    season_filter = request.args.get("season", "all")
    data = _build_owner_summary(get_db(), period, season_filter)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Dharti Agri Rentals - Owner Report", data["period_label"]])
    writer.writerow([])
    writer.writerow(["Metric", "Value"])
    for k, v in data["kpis"].items():
        writer.writerow([k, v])
    writer.writerow([])
    writer.writerow(["Machine Code", "Machine Name", "Category", "Jobs", "Income (INR)", "Running Cost (INR)", "Net Profit (INR)", "Booked Hours", "Utilization %"])
    for m in data["machines"]:
        writer.writerow([
            m["unit_code"], m["name"], m["category"], m["jobs"],
            m["income"], m["running_cost"], m["net_profit"],
            m["booked_hours"], m["utilization_pct"],
        ])
    writer.writerow([])
    writer.writerow(["Village", "Tehsil", "Unpaid Farmers", "Unpaid Jobs", "Amount Owed (INR)", "Oldest Due Date"])
    for vd in data["village_dues"]:
        writer.writerow([
            vd["village_name"], vd["tehsil"], vd["unpaid_farmers"],
            vd["unpaid_jobs"], vd["amount_owed"], vd["oldest_due_date"],
        ])

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=dharti-report-{period}.csv"},
    )


if __name__ == "__main__":
    app.run(debug=True, port=5001)