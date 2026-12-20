"""Flask backend for Dharti Agri Rentals — farm machinery rental management system."""

import csv
import functools
import hashlib
import hmac
import io
import json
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
from email_service import build_bill_email_body, send_bill_email
from seed_data import seed_database
from services.notification_service import (
    get_booking_notifications,
    retry_booking_notification,
    send_booking_notifications,
)
from services.whatsapp_service import get_whatsapp_gateway_status
from sms_service import (
    build_booking_confirmation_hindi,
    build_payment_receipt_hindi,
    build_payment_reminder_hindi,
    detect_source_language,
    dispatch_hindi_sms,
    get_sms_gateway_status,
)
from telephony_service import (
    build_incoming_call_twiml,
    build_reject_twiml,
    end_twilio_call,
    generate_voice_access_token,
    get_telephony_config_status,
    verify_twilio_signature,
)


def _load_env_file() -> None:
    """Load .env inside dharti-agri-rentals/ using python-dotenv or stdlib fallback."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path)
        return
    except ImportError:
        pass
    with open(env_path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_env_file()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dharti-agri-rentals-indore-secret-2026")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)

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
        SELECT u.id, u.username, u.phone, u.email, u.name, u.role, u.village_id,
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


def validate_not_past(booking_date: str, start_time: str | None = None, pricing_unit: str = "hour") -> str | None:
    """Return an error string if the requested booking date or start time is in the past."""
    now = datetime.now()
    today_str = now.date().isoformat()
    if booking_date < today_str:
        return "You cannot book a past date. Please choose today or a future date."
    if booking_date == today_str and pricing_unit != "day" and start_time:
        try:
            slot_min = time_to_minutes(start_time)
        except ValueError:
            return f"Invalid start time: {start_time}"
        now_min = now.hour * 60 + now.minute
        if slot_min < now_min:
            return f"Start time {start_time} has already passed today (current time is {now.strftime('%H:%M')}). Please pick a later time or a future date."
    return None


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
    if role == "worker":
        return redirect(url_for("worker_page"))
    if role == "executive":
        return redirect(url_for("callcenter_page"))
    return redirect(url_for("customer_page"))


@app.route("/")
def index_page():
    return render_template("index.html", user=current_user())


@app.route("/availability")
@login_required
def availability_page():
    return render_template("availability.html", user=g.user)


@app.route("/login")
def login_page():
    user = current_user()
    if user and request.args.get("switch") != "1":
        return redirect(url_for("home_for_role", role=user["role"]))
    return render_template("login.html", user=user, executive_mode=False)


@app.route("/executive/login")
def executive_login_page():
    user = current_user()
    if user and request.args.get("switch") != "1":
        return redirect(url_for("home_for_role", role=user["role"]))
    return render_template("login.html", user=user, executive_mode=True)


@app.route("/customer")
@roles_required("customer", "worker", "admin")
def customer_page():
    return render_template("customer.html", user=g.user)


@app.route("/worker")
@roles_required("worker", "admin")
def worker_page():
    return render_template("worker.html", user=g.user)


@app.route("/admin")
@roles_required("admin")
def admin_page():
    return render_template("admin.html", user=g.user)


@app.route("/owner")
@roles_required("owner", "admin")
def owner_page():
    return render_template("owner.html", user=g.user)


@app.route("/callcenter")
@roles_required("executive", "admin")
def callcenter_page():
    return render_template("callcenter.html", user=g.user)


@app.route("/executive")
@roles_required("executive", "admin")
def executive_redirect():
    return redirect(url_for("callcenter_page"))


@app.route("/bill/<int:customer_id>")
@login_required
def bill_page(customer_id: int):
    if g.user["role"] in ("customer", "worker") and g.user["id"] != customer_id:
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
    email = str(data.get("email", "")).strip()
    password = str(data.get("password", ""))
    village_id = data.get("village_id")
    role = "customer"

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
        INSERT INTO users (username, phone, email, name, role, village_id, password_hash)
        VALUES (NULL, ?, ?, ?, ?, ?, ?)
        """,
        (phone, email, name, role, int(village_id), generate_password_hash(password)),
    )
    db.commit()
    session["user_id"] = cur.lastrowid
    user = current_user()
    redirect_to = "/worker" if role == "worker" else "/customer"
    return jsonify({"user": user, "redirect": redirect_to}), 201


@app.post("/api/auth/login")
def api_login():
    data = request.get_json(silent=True) or {}
    identifier = str(data.get("identifier", "")).strip()
    password = str(data.get("password", ""))
    portal = str(data.get("portal", "")).strip().lower()
    next_url = str(data.get("next", "")).strip()

    if not identifier or not password:
        return jsonify({"error": "Please enter your email, employee ID, or phone number and password."}), 400

    db = get_db()
    digits = normalize_phone(identifier)
    row = db.execute(
        """
        SELECT * FROM users
        WHERE lower(username) = lower(?)
           OR (email != '' AND lower(email) = lower(?))
           OR phone = ?
           OR (? != '' AND phone = ?)
        LIMIT 1
        """,
        (identifier, identifier, identifier, digits, digits),
    ).fetchone()

    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify({"error": "Invalid email/ID or password."}), 401

    if portal == "executive" and row["role"] not in ("executive", "admin"):
        return jsonify({"error": "Access denied. This account does not have Executive Call Center permissions."}), 403

    session.clear()
    session.permanent = True
    session["user_id"] = row["id"]
    user = current_user()
    redirects = {
        "customer": "/customer",
        "worker": "/worker",
        "executive": "/callcenter",
        "admin": "/admin",
        "owner": "/owner",
    }
    target = redirects.get(user["role"], "/")
    if next_url.startswith("/") and not next_url.startswith("//"):
        target = next_url
    return jsonify({"user": user, "redirect": target})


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
    time_slots = [
        dict(r) for r in db.execute(
            "SELECT id, machine_id, label, start_time, end_time FROM time_slots WHERE is_enabled = 1 ORDER BY start_time"
        ).fetchall()
    ]
    return jsonify({
        "villages": villages,
        "services": services,
        "fleet_counts": fleet_counts,
        "active_operators": active_ops,
        "total_operators": total_ops,
        "time_slots": time_slots,
        "today": date.today().isoformat(),
        "current_season": determine_season(date.today().isoformat()),
        "work_hours": {"start": WORK_START_HOUR, "end": WORK_END_HOUR},
        "upi_id": DHARTI_UPI_ID,
        "upi_name": DHARTI_UPI_NAME,
        "sms_gateway": sms_gateway_mode(),
    })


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

    days_val = data.get("days")
    hours_val = data.get("hours")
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

    past_err = validate_not_past(booking_date, start_time, service["pricing_unit"])
    if past_err:
        return jsonify({"error": past_err}), 400

    res = check_slot_options(
        db,
        service_row=service,
        booking_date=booking_date,
        start_time=start_time,
        quantity=quantity,
        days=float(days_val) if days_val is not None and days_val != "" else None,
        hours=float(hours_val) if hours_val is not None and hours_val != "" else None,
        requested_hours=float(req_hours) if req_hours else None,
        preferred_machine_id=int(pref_machine) if pref_machine else None,
        preferred_tool_category=pref_tool_cat,
        preferred_operator_id=int(pref_op) if pref_op else None,
    )
    res["upi_id"] = DHARTI_UPI_ID
    res["upi_link"] = make_upi_link(res["pricing"]["total_amount"], f"Dharti {service['name_en']} {booking_date}")
    # Strip operator phone numbers from unauthenticated availability preview
    if not current_user() or current_user()["role"] in ("customer", "worker"):
        for op in res.get("free_operators", []):
            op.pop("phone", None)
            op.pop("daily_wage", None)
        if res.get("selected_operator"):
            res["selected_operator"].pop("daily_wage", None)
    return jsonify(res)


@app.get("/api/availability")
@login_required
def api_availability_board():
    """Day availability board for /availability (staff timeline vs sanitized customer view)."""
    raw_date = str(request.args.get("date") or date.today().isoformat()).strip()
    service_code = str(request.args.get("service_code") or "").strip() or None
    if service_code == "all":
        service_code = None

    try:
        target_date = datetime.strptime(raw_date, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return jsonify({"error": "Invalid date format. Please use YYYY-MM-DD."}), 400

    db = get_db()
    board = get_day_availability_board(db, target_date, service_code=service_code)

    services_rows = db.execute(
        "SELECT code, name_en, name_hi, pricing_unit, rate, primary_category "
        "FROM service_types ORDER BY is_primary DESC, id ASC"
    ).fetchall()
    board["services"] = [dict(r) for r in services_rows]

    # Staff (admin/owner/executive) get the full board with model details, operator counts, and booking tooltips
    if g.user["role"] in ("admin", "owner", "executive"):
        return jsonify(board)

    # Customers never receive unit codes, booked times/villages, or operator counts
    sanitized_machines = []
    for m in board["machines"]:
        sanitized_machines.append({
            "category": m["category"],
            "status": m["status"],
            "hours": [
                {
                    "hour": slot["hour"],
                    "time": slot["time"],
                    "state": slot["state"],
                    "label": "Free" if slot["state"] == "free" else ("Under Maintenance" if slot["state"] == "maintenance" else "Booked"),
                }
                for slot in m["hours"]
            ],
        })

    return jsonify({
        "date": board["date"],
        "work_start_hour": board["work_start_hour"],
        "work_end_hour": board["work_end_hour"],
        "hours": board["hours"],
        "services": board["services"],
        "machines": sanitized_machines,
    })


# ---------------------------------------------------------------------------
# Bookings API
# ---------------------------------------------------------------------------

@app.get("/api/bookings")
@login_required
def api_list_bookings():
    db = get_db()
    params = []
    clauses = []

    if g.user["role"] in ("customer", "worker"):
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
    sms_consent = bool(data.get("sms_consent", False))
    whatsapp_consent = bool(data.get("whatsapp_consent", False))
    tool_category = data.get("tool_category") or None
    pref_machine_id = data.get("machine_id") or None
    pref_operator_id = data.get("operator_id") or None
    req_hours = data.get("requested_hours") or None
    days_val = data.get("days")
    hours_val = data.get("hours")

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

    past_err = validate_not_past(booking_date, start_time, service["pricing_unit"])
    if past_err:
        return jsonify({"error": past_err}), 400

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

    booking_email = str(data.get("email", "")).strip()

    # Atomic check-and-insert to prevent double booking of machine, tractor, or operator
    try:
        db.execute("BEGIN IMMEDIATE")
        check = check_slot_options(
            db,
            service_row=service,
            booking_date=booking_date,
            start_time=start_time,
            quantity=quantity,
            days=float(days_val) if days_val is not None and days_val != "" else None,
            hours=float(hours_val) if hours_val is not None and hours_val != "" else None,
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
        eff_qty = pricing["quantity"]
        days_logged = pricing["days"]
        hours_logged = eff_qty if unit == "hour" else round(days_logged * check["duration_hours"], 2) if unit == "acre" else pricing["hours"]
        acres_logged = eff_qty if unit == "acre" else land_acres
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
                paid_amount, upi_ref, status, field_notes, sms_consent, whatsapp_consent
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, ?, ?)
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
                eff_qty,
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
                1 if sms_consent else 0,
                1 if whatsapp_consent else 0,
            ),
        )
        booking_id = cur.lastrowid

        db.execute(
            "UPDATE users SET sms_consent = ?, whatsapp_consent = ? WHERE id = ?",
            (1 if sms_consent else 0, 1 if whatsapp_consent else 0, customer_id),
        )
        if booking_email and "@" in booking_email:
            db.execute("UPDATE users SET email = ? WHERE id = ?", (booking_email, customer_id))

        if paid_amount > 0:
            db.execute(
                """
                INSERT INTO payments (booking_id, customer_id, amount, method, reference, note, recorded_by)
                VALUES (?, ?, ?, 'UPI', ?, 'Paid during booking', ?)
                """,
                (booking_id, customer_id, paid_amount, upi_ref, g.user["id"]),
            )

        full_booking = fetch_full_booking(db, booking_id)
        db.commit()
    except Exception:
        db.rollback()
        raise

    # Dispatch WhatsApp independently AFTER booking is safely committed
    notifications = send_booking_notifications(
        db,
        booking_id,
        sms_consent=False,
        whatsapp_consent=whatsapp_consent,
        sms_callback_url=_absolute_callback_url("/webhooks/twilio/sms-status"),
    )

    # Also send bill email if user has an email address
    email_result = None
    cust_email_row = db.execute("SELECT email FROM users WHERE id = ?", (customer_id,)).fetchone()
    recipient_email = booking_email or (cust_email_row["email"].strip() if cust_email_row and cust_email_row["email"] else "")
    if recipient_email and "@" in recipient_email:
        bill_payload = _build_bill_payload(db, customer_id)
        if bill_payload:
            subj, body = build_bill_email_body(bill_payload)
            email_result = send_bill_email(recipient_email, subj, body)

    full_booking = fetch_full_booking(db, booking_id)
    full_booking["upi_link"] = make_upi_link(full_booking["due_amount"] or full_booking["total_amount"], f"Dharti {booking_code}")
    return jsonify({
        "booking": full_booking,
        "notifications": notifications,
        "email_result": email_result,
        "message": "Booking confirmed!",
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
    if g.user["role"] in ("customer", "worker") and existing["customer_id"] != g.user["id"]:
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

def _build_bill_payload(db, customer_id: int) -> dict | None:
    cust = db.execute(
        """
        SELECT u.id, u.name, u.phone, u.email, u.role, v.name AS village_name, v.tehsil
        FROM users u
        LEFT JOIN villages v ON v.id = u.village_id
        WHERE u.id = ?
        """,
        (customer_id,),
    ).fetchone()
    if not cust:
        return None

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
    total_subtotal = 0.0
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

        total_subtotal += float(d["subtotal"])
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

    return {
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
            "total_subtotal": round(total_subtotal, 2),
            "total_billed": round(total_billed, 2),
            "total_paid": round(total_paid, 2),
            "balance_due": balance_due,
        },
        "reminder": reminder_banner,
        "items": items,
        "payments": payments,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


@app.get("/api/bills/<int:customer_id>")
@login_required
def api_customer_bill(customer_id: int):
    if g.user["role"] in ("customer", "worker") and g.user["id"] != customer_id:
        return jsonify({"error": "Access denied."}), 403
    payload = _build_bill_payload(get_db(), customer_id)
    if not payload:
        return jsonify({"error": "Farmer account not found."}), 404
    return jsonify(payload)


@app.post("/api/bills/<int:customer_id>/send-email")
@login_required
def api_send_bill_email(customer_id: int):
    if g.user["role"] in ("customer", "worker") and g.user["id"] != customer_id:
        return jsonify({"error": "Access denied."}), 403
    db = get_db()
    data = request.get_json(silent=True) or {}
    email_override = str(data.get("email", "")).strip()
    if email_override:
        if "@" not in email_override or "." not in email_override:
            return jsonify({"error": "Please enter a valid email address."}), 400
        db.execute("UPDATE users SET email = ? WHERE id = ?", (email_override, customer_id))
        db.commit()

    bill = _build_bill_payload(db, customer_id)
    if not bill:
        return jsonify({"error": "Farmer account not found."}), 404

    recipient = email_override or (bill["customer"].get("email") or "").strip()
    if not recipient or "@" not in recipient:
        return jsonify({"error": "Please enter an Email ID to send the bill."}), 400

    subject, body = build_bill_email_body(bill)
    res = send_bill_email(recipient, subject, body)
    if res["status"] == "FAILED":
        return jsonify({"error": f"Email delivery failed: {res['error']}", "result": res}), 502

    note = "Bill sent via SMTP!" if res["status"] == "SENT" else "Bill email simulated (add SMTP settings in .env to send live)."
    return jsonify({"result": res, "message": f"{note} ({recipient})"})


@app.post("/api/bookings/<int:booking_id>/pay")
@login_required
def api_pay_booking(booking_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    b = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not b:
        return jsonify({"error": "Booking not found."}), 404

    if g.user["role"] in ("customer", "worker") and b["customer_id"] != g.user["id"]:
        return jsonify({"error": "Access denied."}), 403

    due = round(max(0.0, float(b["total_amount"]) - float(b["paid_amount"])), 2)
    if due <= 0.01:
        return jsonify({"error": "This booking is already fully paid."}), 400

    method = str(data.get("method", "UPI")).upper().strip()
    if method not in ("UPI", "COD"):
        return jsonify({"error": "Payment method must be UPI or COD."}), 400
    if g.user["role"] in ("customer", "worker") and method != "UPI":
        return jsonify({"error": "Online users can pay pending bills via UPI. For cash (COD), our admin will mark it received."}), 400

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

    db.commit()

    return jsonify({
        "booking": fetch_full_booking(db, booking_id),
        "message": f"₹{amount:,.0f} recorded ({method}).",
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
               op.name AS assigned_operator_name,
               op.code AS assigned_operator_code,
               (SELECT COUNT(*) FROM bookings b
                WHERE (b.machine_id = m.id OR b.coupled_tractor_id = m.id)
                  AND b.booking_date = ? AND b.status != 'cancelled') AS jobs_today
        FROM machines m
        LEFT JOIN operators op ON op.id = m.assigned_operator_id
        ORDER BY m.category, m.unit_code
        """,
        (today,),
    ).fetchall()
    return jsonify({"machines": [dict(r) for r in rows]})


def _generate_machine_code(db, category: str) -> str:
    prefix_map = {
        "tractor": "TR",
        "seed_drill": "SD",
        "combine_harvester": "CH",
        "straw_reaper": "SR",
        "battery_sprayer": "BS",
        "water_pump": "WP",
    }
    clean_cat = re.sub(r"[^a-zA-Z0-9]+", "_", category.strip().lower()).strip("_")
    prefix = prefix_map.get(clean_cat)
    if not prefix:
        parts = [p[0].upper() for p in clean_cat.split("_") if p]
        prefix = "".join(parts[:3]) if len(parts) >= 2 else (clean_cat[:3].upper() or "EQ")

    rows = db.execute("SELECT unit_code FROM machines WHERE unit_code LIKE ?", (f"{prefix}-%",)).fetchall()
    max_num = 0
    for r in rows:
        m = re.match(rf"^{re.escape(prefix)}-(\d+)$", r["unit_code"])
        if m:
            max_num = max(max_num, int(m.group(1)))
    seq = max_num + 1
    code = f"{prefix}-{seq:02d}"
    while db.execute("SELECT 1 FROM machines WHERE unit_code = ?", (code,)).fetchone():
        seq += 1
        code = f"{prefix}-{seq:02d}"
    return code


@app.post("/api/machines")
@roles_required("admin")
def api_add_machine():
    data = request.get_json(silent=True) or {}
    raw_cat = str(data.get("category", "")).strip().lower()
    category = re.sub(r"[^a-z0-9]+", "_", raw_cat).strip("_")
    if not category:
        return jsonify({"error": "Category is required."}), 400

    brand_model = str(data.get("brand_model", "")).strip()
    base_name = str(data.get("name", "")).strip()
    custom_code = str(data.get("unit_code", "")).strip().upper()
    deposit_amount = max(0.0, float(data.get("deposit_amount", 0) or 0))
    rental_price = max(0.0, float(data.get("rental_price", 0) or 0))
    assigned_op_id = int(data["assigned_operator_id"]) if data.get("assigned_operator_id") else None
    status = data.get("status", "active")
    if status not in ("active", "maintenance", "retired"):
        status = "active"
    notes = str(data.get("notes", "")).strip()
    try:
        qty = max(1, min(20, int(data.get("quantity", 1) or 1)))
    except (ValueError, TypeError):
        qty = 1

    db = get_db()
    if custom_code and qty == 1 and db.execute("SELECT 1 FROM machines WHERE unit_code = ?", (custom_code,)).fetchone():
        return jsonify({"error": f"Machine code {custom_code} already exists."}), 409

    created = []
    cat_label = category.replace("_", " ").title()
    for idx in range(qty):
        if custom_code and qty == 1:
            unit_code = custom_code
        elif custom_code and qty > 1:
            unit_code = f"{custom_code}-{idx + 1:02d}"
            while db.execute("SELECT 1 FROM machines WHERE unit_code = ?", (unit_code,)).fetchone():
                unit_code = _generate_machine_code(db, category)
        else:
            unit_code = _generate_machine_code(db, category)

        display_name = base_name
        if not display_name:
            display_name = f"{cat_label} ({brand_model}) {unit_code}" if brand_model else f"{cat_label} {unit_code}"
        elif qty > 1:
            display_name = f"{base_name} ({unit_code})"

        cur = db.execute(
            """
            INSERT INTO machines (unit_code, name, category, brand_model, deposit_amount, rental_price, assigned_operator_id, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (unit_code, display_name, category, brand_model, deposit_amount, rental_price, assigned_op_id, status, notes),
        )
        row = db.execute("SELECT * FROM machines WHERE id = ?", (cur.lastrowid,)).fetchone()
        created.append(dict(row))

    db.commit()
    return jsonify({"machine": created[0], "machines": created, "count": len(created)}), 201


@app.patch("/api/machines/<int:machine_id>")
@roles_required("admin")
def api_update_machine(machine_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    m = db.execute("SELECT * FROM machines WHERE id = ?", (machine_id,)).fetchone()
    if not m:
        return jsonify({"error": "Machine not found."}), 404
    updates, params = [], []
    if "name" in data and str(data["name"]).strip():
        updates.append("name = ?")
        params.append(str(data["name"]).strip())
    if "category" in data and str(data["category"]).strip():
        updates.append("category = ?")
        params.append(re.sub(r"[^a-z0-9]+", "_", str(data["category"]).strip().lower()).strip("_"))
    if "brand_model" in data:
        updates.append("brand_model = ?")
        params.append(str(data["brand_model"]).strip())
    if "status" in data and data["status"] in ("active", "maintenance", "retired"):
        updates.append("status = ?")
        params.append(data["status"])
    if "notes" in data:
        updates.append("notes = ?")
        params.append(str(data["notes"]))
    if "deposit_amount" in data:
        updates.append("deposit_amount = ?")
        params.append(max(0.0, float(data["deposit_amount"] or 0)))
    if "rental_price" in data:
        updates.append("rental_price = ?")
        params.append(max(0.0, float(data["rental_price"] or 0)))
    if "assigned_operator_id" in data:
        op_id = int(data["assigned_operator_id"]) if data["assigned_operator_id"] else None
        updates.append("assigned_operator_id = ?")
        params.append(op_id)
    if not updates:
        return jsonify({"error": "No valid updates supplied."}), 400
    params.append(machine_id)
    db.execute(f"UPDATE machines SET {', '.join(updates)} WHERE id = ?", params)
    db.commit()
    row = db.execute(
        """
        SELECT m.*, op.name AS assigned_operator_name, op.code AS assigned_operator_code
        FROM machines m LEFT JOIN operators op ON op.id = m.assigned_operator_id
        WHERE m.id = ?
        """,
        (machine_id,),
    ).fetchone()
    return jsonify({"machine": dict(row)})


@app.delete("/api/machines/<int:machine_id>")
@roles_required("admin")
def api_delete_machine(machine_id: int):
    db = get_db()
    m = db.execute("SELECT * FROM machines WHERE id = ?", (machine_id,)).fetchone()
    if not m:
        return jsonify({"error": "Machine not found."}), 404
    has_bookings = db.execute(
        "SELECT 1 FROM bookings WHERE machine_id = ? OR coupled_tractor_id = ? LIMIT 1",
        (machine_id, machine_id),
    ).fetchone()
    if has_bookings:
        db.execute("UPDATE machines SET status = 'retired' WHERE id = ?", (machine_id,))
        db.commit()
        return jsonify({"ok": True, "retired": True, "message": f"{m['unit_code']} has existing bookings so it was marked Retired instead of hard-deleted."})
    db.execute("DELETE FROM machines WHERE id = ?", (machine_id,))
    db.commit()
    return jsonify({"ok": True, "retired": False, "message": f"Machine {m['unit_code']} deleted."})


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
        assigned_machines = [
            dict(am) for am in db.execute(
                "SELECT id, unit_code, name, category, status FROM machines WHERE assigned_operator_id = ? ORDER BY unit_code",
                (op["id"],),
            ).fetchall()
        ]
        d["assigned_machines"] = assigned_machines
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


@app.post("/api/operators")
@roles_required("admin")
def api_add_operator():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    phone = normalize_phone(data.get("phone", ""))
    code = str(data.get("code", "")).strip().upper()
    skills = str(data.get("skills", "tractor_rotavator")).strip() or "tractor_rotavator"
    address = str(data.get("address", "")).strip()
    shift_start = str(data.get("shift_start", "06:00")).strip() or "06:00"
    shift_end = str(data.get("shift_end", "20:00")).strip() or "20:00"
    daily_wage = max(0.0, float(data.get("daily_wage", 600) or 600))
    status = data.get("status", "active")
    if status not in ("active", "on_leave", "inactive"):
        status = "active"
    village_id = int(data["village_id"]) if data.get("village_id") else None
    assigned_machine_id = int(data["assigned_machine_id"]) if data.get("assigned_machine_id") else None

    if len(name) < 2:
        return jsonify({"error": "Worker name is required."}), 400
    if len(phone) != 10:
        return jsonify({"error": "Valid 10-digit phone number is required."}), 400

    db = get_db()
    if db.execute("SELECT 1 FROM operators WHERE phone = ?", (phone,)).fetchone():
        return jsonify({"error": "A worker with this phone number already exists."}), 409

    if not code:
        cnt = db.execute("SELECT COUNT(*) FROM operators").fetchone()[0] + 1
        code = f"OP-{cnt:02d}"
        while db.execute("SELECT 1 FROM operators WHERE code = ?", (code,)).fetchone():
            cnt += 1
            code = f"OP-{cnt:02d}"
    elif db.execute("SELECT 1 FROM operators WHERE code = ?", (code,)).fetchone():
        return jsonify({"error": f"Worker ID {code} already exists."}), 409

    cur = db.execute(
        """
        INSERT INTO operators (code, name, phone, skills, shift_start, shift_end, daily_wage, village_id, address, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (code, name, phone, skills, shift_start, shift_end, daily_wage, village_id, address, status),
    )
    op_id = cur.lastrowid
    if assigned_machine_id:
        db.execute("UPDATE machines SET assigned_operator_id = ? WHERE id = ?", (op_id, assigned_machine_id))

    # Automatically create a worker login account so they can log in immediately
    raw_password = str(data.get("password", "")).strip() or "worker123"
    account_created = False
    if not db.execute("SELECT 1 FROM users WHERE phone = ?", (phone,)).fetchone():
        default_vid = village_id
        if not default_vid:
            v_row = db.execute("SELECT id FROM villages ORDER BY id LIMIT 1").fetchone()
            default_vid = v_row["id"] if v_row else None
        db.execute(
            """
            INSERT INTO users (username, phone, email, name, role, village_id, password_hash)
            VALUES (NULL, ?, ?, ?, 'worker', ?, ?)
            """,
            (phone, str(data.get("email", "")).strip(), name, default_vid, generate_password_hash(raw_password)),
        )
        account_created = True

    db.commit()
    row = db.execute("SELECT * FROM operators WHERE id = ?", (op_id,)).fetchone()
    msg = f"Worker {code} added."
    if account_created:
        msg = f"Worker {code} added & login account created (Phone: {phone}, Pass: {raw_password})."
    return jsonify({"operator": dict(row), "account_created": account_created, "message": msg}), 201


@app.patch("/api/operators/<int:op_id>")
@roles_required("admin")
def api_update_operator(op_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    if not db.execute("SELECT 1 FROM operators WHERE id = ?", (op_id,)).fetchone():
        return jsonify({"error": "Operator not found."}), 404
    updates, params = [], []
    if "name" in data and str(data["name"]).strip():
        updates.append("name = ?")
        params.append(str(data["name"]).strip())
    if "phone" in data:
        ph = normalize_phone(data["phone"])
        if len(ph) != 10:
            return jsonify({"error": "Valid 10-digit phone number is required."}), 400
        updates.append("phone = ?")
        params.append(ph)
    if "address" in data:
        updates.append("address = ?")
        params.append(str(data["address"]).strip())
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

    if updates:
        params.append(op_id)
        db.execute(f"UPDATE operators SET {', '.join(updates)} WHERE id = ?", params)

    if "assigned_machine_id" in data:
        m_id = int(data["assigned_machine_id"]) if data["assigned_machine_id"] else None
        db.execute("UPDATE machines SET assigned_operator_id = NULL WHERE assigned_operator_id = ?", (op_id,))
        if m_id:
            db.execute("UPDATE machines SET assigned_operator_id = ? WHERE id = ?", (op_id, m_id))

    if not updates and "assigned_machine_id" not in data:
        return jsonify({"error": "No valid updates provided."}), 400

    db.commit()
    row = db.execute("SELECT * FROM operators WHERE id = ?", (op_id,)).fetchone()
    return jsonify({"operator": dict(row), "message": "Worker updated."})


@app.delete("/api/operators/<int:op_id>")
@roles_required("admin")
def api_delete_operator(op_id: int):
    db = get_db()
    op = db.execute("SELECT * FROM operators WHERE id = ?", (op_id,)).fetchone()
    if not op:
        return jsonify({"error": "Worker not found."}), 404
    db.execute("UPDATE machines SET assigned_operator_id = NULL WHERE assigned_operator_id = ?", (op_id,))
    has_bookings = db.execute("SELECT 1 FROM bookings WHERE operator_id = ? LIMIT 1", (op_id,)).fetchone()
    if has_bookings:
        db.execute("UPDATE operators SET status = 'inactive' WHERE id = ?", (op_id,))
        db.commit()
        return jsonify({"ok": True, "deactivated": True, "message": f"{op['code']} has existing bookings so they were deactivated instead of hard-deleted."})
    db.execute("DELETE FROM operators WHERE id = ?", (op_id,))
    db.commit()
    return jsonify({"ok": True, "deactivated": False, "message": f"Worker {op['code']} deleted."})


@app.get("/api/admin/workers")
@roles_required("admin")
def api_admin_list_workers():
    db = get_db()
    rows = db.execute(
        """
        SELECT u.id, u.name, u.phone, u.email, u.created_at,
               v.id AS village_id, v.name AS village_name,
               COUNT(CASE WHEN wj.status != 'cancelled' THEN 1 END) AS joined_jobs
        FROM users u
        LEFT JOIN villages v ON v.id = u.village_id
        LEFT JOIN worker_jobs wj ON wj.worker_id = u.id
        WHERE u.role = 'worker'
        GROUP BY u.id
        ORDER BY u.id DESC
        """
    ).fetchall()
    return jsonify({"workers": [dict(r) for r in rows]})


@app.post("/api/admin/workers")
@roles_required("admin")
def api_admin_create_worker():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    phone = normalize_phone(data.get("phone", ""))
    email = str(data.get("email", "")).strip()
    password = str(data.get("password", ""))
    village_id = data.get("village_id") or None

    if len(name) < 2:
        return jsonify({"error": "Worker full name is required."}), 400
    if len(phone) != 10:
        return jsonify({"error": "Valid 10-digit mobile number is required."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400

    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE phone = ?", (phone,)).fetchone():
        return jsonify({"error": "An account with this phone number already exists."}), 409

    if village_id:
        v = db.execute("SELECT id FROM villages WHERE id = ?", (int(village_id),)).fetchone()
        if not v:
            return jsonify({"error": "Selected village was not found."}), 400
        vid = v["id"]
    else:
        v = db.execute("SELECT id FROM villages ORDER BY id LIMIT 1").fetchone()
        vid = v["id"] if v else None

    cur = db.execute(
        """
        INSERT INTO users (username, phone, email, name, role, village_id, password_hash)
        VALUES (NULL, ?, ?, ?, 'worker', ?, ?)
        """,
        (phone, email, name, vid, generate_password_hash(password)),
    )
    db.commit()
    row = db.execute(
        """
        SELECT u.id, u.name, u.phone, u.email, u.created_at, v.name AS village_name
        FROM users u LEFT JOIN villages v ON v.id = u.village_id
        WHERE u.id = ?
        """,
        (cur.lastrowid,),
    ).fetchone()
    return jsonify({"worker": dict(row), "message": f"Worker account created for {name}."}), 201


@app.route("/api/timeslots", methods=["GET", "POST"])
@roles_required("admin", "owner")
def api_timeslots():
    db = get_db()
    if request.method == "GET":
        slots = [
            dict(r) for r in db.execute(
                """
                SELECT ts.*, m.unit_code, m.name AS machine_name
                FROM time_slots ts
                LEFT JOIN machines m ON m.id = ts.machine_id
                ORDER BY ts.start_time, ts.id
                """
            ).fetchall()
        ]
        blocked = [
            dict(r) for r in db.execute(
                """
                SELECT bs.*, m.unit_code, m.name AS machine_name
                FROM blocked_slots bs
                LEFT JOIN machines m ON m.id = bs.machine_id
                ORDER BY bs.block_date DESC, bs.start_time
                LIMIT 100
                """
            ).fetchall()
        ]
        return jsonify({"time_slots": slots, "blocked_slots": blocked})

    if g.user["role"] != "admin":
        return jsonify({"error": "Only Admin can modify time slots."}), 403

    data = request.get_json(silent=True) or {}
    label = str(data.get("label", "")).strip()
    start_time = str(data.get("start_time", "")).strip()
    end_time = str(data.get("end_time", "")).strip()
    machine_id = int(data["machine_id"]) if data.get("machine_id") else None
    is_enabled = 1 if data.get("is_enabled", True) else 0

    try:
        s_min = time_to_minutes(start_time)
        e_min = time_to_minutes(end_time)
        if e_min <= s_min:
            return jsonify({"error": "End time must be after start time."}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not label:
        label = f"{start_time} – {end_time}"

    cur = db.execute(
        "INSERT INTO time_slots (machine_id, label, start_time, end_time, is_enabled) VALUES (?, ?, ?, ?, ?)",
        (machine_id, label, start_time, end_time, is_enabled),
    )
    db.commit()
    row = db.execute("SELECT * FROM time_slots WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"time_slot": dict(row), "message": "Time slot added."}), 201


@app.route("/api/timeslots/<int:slot_id>", methods=["PATCH", "DELETE"])
@roles_required("admin")
def api_timeslot_detail(slot_id: int):
    db = get_db()
    slot = db.execute("SELECT * FROM time_slots WHERE id = ?", (slot_id,)).fetchone()
    if not slot:
        return jsonify({"error": "Time slot not found."}), 404

    if request.method == "DELETE":
        db.execute("DELETE FROM time_slots WHERE id = ?", (slot_id,))
        db.commit()
        return jsonify({"ok": True, "message": "Time slot deleted."})

    data = request.get_json(silent=True) or {}
    updates, params = [], []
    if "label" in data and str(data["label"]).strip():
        updates.append("label = ?")
        params.append(str(data["label"]).strip())
    if "start_time" in data:
        time_to_minutes(data["start_time"])
        updates.append("start_time = ?")
        params.append(data["start_time"])
    if "end_time" in data:
        time_to_minutes(data["end_time"])
        updates.append("end_time = ?")
        params.append(data["end_time"])
    if "machine_id" in data:
        updates.append("machine_id = ?")
        params.append(int(data["machine_id"]) if data["machine_id"] else None)
    if "is_enabled" in data:
        updates.append("is_enabled = ?")
        params.append(1 if data["is_enabled"] else 0)

    if not updates:
        return jsonify({"error": "No valid updates provided."}), 400
    params.append(slot_id)
    db.execute(f"UPDATE time_slots SET {', '.join(updates)} WHERE id = ?", params)
    db.commit()
    row = db.execute("SELECT * FROM time_slots WHERE id = ?", (slot_id,)).fetchone()
    return jsonify({"time_slot": dict(row), "message": "Time slot updated."})


@app.post("/api/blocked-slots")
@roles_required("admin")
def api_add_blocked_slot():
    data = request.get_json(silent=True) or {}
    block_date = str(data.get("block_date", "")).strip()
    start_time = str(data.get("start_time", "")).strip()
    end_time = str(data.get("end_time", "")).strip()
    reason = str(data.get("reason", "")).strip()
    machine_id = int(data["machine_id"]) if data.get("machine_id") else None

    try:
        datetime.strptime(block_date, "%Y-%m-%d")
        if time_to_minutes(end_time) <= time_to_minutes(start_time):
            return jsonify({"error": "End time must be after start time."}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_db()
    cur = db.execute(
        "INSERT INTO blocked_slots (machine_id, block_date, start_time, end_time, reason) VALUES (?, ?, ?, ?, ?)",
        (machine_id, block_date, start_time, end_time, reason),
    )
    db.commit()
    row = db.execute("SELECT * FROM blocked_slots WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"blocked_slot": dict(row), "message": "Date/time slot blocked."}), 201


@app.delete("/api/blocked-slots/<int:block_id>")
@roles_required("admin")
def api_delete_blocked_slot(block_id: int):
    db = get_db()
    db.execute("DELETE FROM blocked_slots WHERE id = ?", (block_id,))
    db.commit()
    return jsonify({"ok": True, "message": "Blocked slot removed."})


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


# ---------------------------------------------------------------------------
# Worker Jobs API
# ---------------------------------------------------------------------------

@app.get("/api/worker/dashboard")
@roles_required("worker", "admin")
def api_worker_dashboard():
    db = get_db()
    open_jobs = [
        dict(r) for r in db.execute(
            """
            SELECT b.id, b.booking_code, b.booking_date, b.end_date, b.start_time, b.end_time,
                   b.crop, b.land_acres, b.status, b.field_notes,
                   v.name AS village_name,
                   st.name_en AS service_name_en,
                   m.unit_code
            FROM bookings b
            JOIN villages v ON v.id = b.village_id
            JOIN service_types st ON st.id = b.service_type_id
            JOIN machines m ON m.id = b.machine_id
            WHERE b.status IN ('confirmed', 'in_progress')
            ORDER BY b.booking_date ASC, b.start_time ASC
            LIMIT 60
            """
        ).fetchall()
    ]
    my_jobs = [
        dict(r) for r in db.execute(
            """
            SELECT wj.*, b.booking_code, v.name AS village_name, st.name_en AS service_name_en
            FROM worker_jobs wj
            LEFT JOIN bookings b ON b.id = wj.booking_id
            LEFT JOIN villages v ON v.id = b.village_id
            LEFT JOIN service_types st ON st.id = b.service_type_id
            WHERE wj.worker_id = ?
            ORDER BY wj.created_at DESC, wj.id DESC
            """,
            (g.user["id"],),
        ).fetchall()
    ]
    return jsonify({
        "today": date.today().isoformat(),
        "open_jobs": open_jobs,
        "my_jobs": my_jobs,
    })


@app.post("/api/worker/join")
@roles_required("worker", "admin")
def api_worker_join():
    data = request.get_json(silent=True) or {}
    booking_id = data.get("booking_id") or None
    work_date = str(data.get("work_date") or date.today().isoformat()).strip()
    notes = str(data.get("notes", "")).strip()
    job_title = str(data.get("job_title", "")).strip()

    try:
        datetime.strptime(work_date, "%Y-%m-%d")
        hours_per_day = float(data.get("hours_per_day", 0))
        duration_days = int(data.get("duration_days", 1))
        if hours_per_day <= 0 or hours_per_day > 24:
            raise ValueError("Hours per day must be between 0.5 and 24.")
        if duration_days < 1 or duration_days > 365:
            raise ValueError("Duration days must be at least 1.")
    except (ValueError, TypeError) as exc:
        return jsonify({"error": f"Invalid shift details: {exc}"}), 400

    db = get_db()
    if booking_id:
        b = db.execute(
            """
            SELECT b.id, b.booking_code, st.name_en, v.name AS village_name
            FROM bookings b
            JOIN service_types st ON st.id = b.service_type_id
            JOIN villages v ON v.id = b.village_id
            WHERE b.id = ? AND b.status != 'cancelled'
            """,
            (int(booking_id),),
        ).fetchone()
        if not b:
            return jsonify({"error": "Selected job was not found or is cancelled."}), 404
        if not job_title:
            job_title = f"{b['booking_code']} — {b['name_en']} ({b['village_name']})"
    elif not job_title:
        job_title = "General Farm / Machine Work"

    cur = db.execute(
        """
        INSERT INTO worker_jobs (worker_id, booking_id, job_title, work_date, hours_per_day, duration_days, notes, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'joined')
        """,
        (g.user["id"], int(booking_id) if booking_id else None, job_title, work_date, hours_per_day, duration_days, notes),
    )
    db.commit()
    row = db.execute("SELECT * FROM worker_jobs WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"job": dict(row), "message": "Joined job! Your day, hours/day, and duration have been submitted."}), 201


@app.post("/api/worker/jobs/<int:job_id>/cancel")
@roles_required("worker", "admin")
def api_worker_cancel_job(job_id: int):
    db = get_db()
    row = db.execute("SELECT * FROM worker_jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return jsonify({"error": "Work entry not found."}), 404
    if g.user["role"] == "worker" and row["worker_id"] != g.user["id"]:
        return jsonify({"error": "Access denied."}), 403
    db.execute("UPDATE worker_jobs SET status = 'cancelled' WHERE id = ?", (job_id,))
    db.commit()
    return jsonify({"ok": True})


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


# ---------------------------------------------------------------------------
# Integrated Call Center Module APIs (Shared DB, Shared Auth, Shared Engine)
# ---------------------------------------------------------------------------

def _public_request_url() -> str:
    public_base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if public_base:
        qs = f"?{request.query_string.decode('utf-8')}" if request.query_string else ""
        return f"{public_base}{request.path}{qs}"
    return request.url


def _absolute_callback_url(path: str) -> str:
    public_base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if public_base:
        return f"{public_base}{path}"
    return request.url_root.rstrip("/") + path


def _fetch_calls_enriched(db, where_sql: str = "", params: tuple | list = (), order_sql: str = "c.created_at DESC, c.id DESC", limit: int = 200):
    rows = db.execute(
        f"""
        SELECT c.*,
               COALESCE(
                   NULLIF(NULLIF(TRIM(c.caller_name), ''), 'Unknown Farmer'),
                   u.name,
                   'Unknown Farmer'
               ) AS display_name,
               u.village_id AS farmer_village_id,
               v.name AS farmer_village_name,
               b.booking_code,
               h.name AS handled_by_name
        FROM calls c
        LEFT JOIN users u ON u.id = c.farmer_id OR (c.farmer_id IS NULL AND u.phone = c.caller_phone AND u.role = 'customer')
        LEFT JOIN villages v ON v.id = u.village_id
        LEFT JOIN bookings b ON b.id = c.booking_id
        LEFT JOIN users h ON h.id = c.handled_by
        {where_sql}
        ORDER BY {order_sql}
        LIMIT {int(limit)}
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/callcenter/overview")
@roles_required("executive", "admin")
def api_callcenter_overview():
    db = get_db()
    total_calls = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    incoming_calls = db.execute("SELECT COUNT(*) FROM calls WHERE direction = 'inbound'").fetchone()[0]
    answered_calls = db.execute("SELECT COUNT(*) FROM calls WHERE status IN ('completed', 'in_progress')").fetchone()[0]
    missed_calls = db.execute("SELECT COUNT(*) FROM calls WHERE status IN ('missed', 'no_answer', 'rejected')").fetchone()[0]
    waiting_calls = db.execute("SELECT COUNT(*) FROM calls WHERE status = 'ringing'").fetchone()[0]
    call_bookings = db.execute("SELECT COUNT(*) FROM bookings WHERE source = 'callcenter' AND status != 'cancelled'").fetchone()[0]
    call_revenue = db.execute(
        "SELECT COALESCE(SUM(total_amount), 0) FROM bookings WHERE source = 'callcenter' AND status != 'cancelled'"
    ).fetchone()[0]
    sms_sent = db.execute(
        "SELECT COUNT(*) FROM sms_messages WHERE status IN ('sent', 'delivered', 'queued')"
    ).fetchone()[0]
    sms_failed = db.execute(
        "SELECT COUNT(*) FROM sms_messages WHERE status IN ('failed', 'undelivered', 'not_sent')"
    ).fetchone()[0]

    recent_calls = _fetch_calls_enriched(db, order_sql="c.id DESC", limit=8)
    recent_bookings = [
        dict(r) for r in db.execute(
            """
            SELECT b.id, b.booking_code, b.customer_id, b.farmer_name, b.farmer_phone,
                   b.booking_date, b.end_date, b.start_time, b.end_time, b.total_amount,
                   b.payment_status, b.status, b.source,
                   v.name AS village_name, st.name_en AS service_name_en, m.unit_code
            FROM bookings b
            JOIN villages v ON v.id = b.village_id
            JOIN service_types st ON st.id = b.service_type_id
            JOIN machines m ON m.id = b.machine_id
            WHERE b.source = 'callcenter'
            ORDER BY b.id DESC
            LIMIT 8
            """
        ).fetchall()
    ]

    return jsonify({
        "kpis": {
            "total_calls": total_calls,
            "incoming_calls": incoming_calls,
            "answered_calls": answered_calls,
            "missed_calls": missed_calls,
            "waiting_calls": waiting_calls,
            "call_bookings": call_bookings,
            "call_revenue": round(float(call_revenue or 0), 2),
            "sms_sent": sms_sent,
            "sms_failed": sms_failed,
        },
        "recent_calls": recent_calls,
        "recent_bookings": recent_bookings,
        "telephony": get_telephony_config_status(),
        "sms_gateway": get_sms_gateway_status(),
        "whatsapp_gateway": get_whatsapp_gateway_status(),
    })


@app.route("/api/admin/executives", methods=["GET", "POST"])
@roles_required("admin")
def api_admin_executives():
    """Allow Admin to view and create additional Call Center Executive accounts."""
    db = get_db()
    if request.method == "GET":
        rows = db.execute(
            """
            SELECT u.id, u.username, u.phone, u.email, u.name, u.role, u.created_at,
                   v.name AS village_name
            FROM users u
            LEFT JOIN villages v ON v.id = u.village_id
            WHERE u.role = 'executive'
            ORDER BY u.id DESC
            """
        ).fetchall()
        return jsonify({"executives": [dict(r) for r in rows]})

    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    username = str(data.get("username", "")).strip()
    phone = normalize_phone(data.get("phone", ""))
    password = str(data.get("password", ""))
    village_id = data.get("village_id")

    if len(name) < 2:
        return jsonify({"error": "Executive full name is required."}), 400
    if not email or "@" not in email:
        return jsonify({"error": "A valid executive email address is required."}), 400
    if len(phone) != 10:
        return jsonify({"error": "A valid 10-digit mobile number is required."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400

    if not username:
        username = email.split("@")[0]

    if db.execute(
        "SELECT 1 FROM users WHERE phone = ? OR lower(username) = lower(?) OR (email != '' AND lower(email) = ?)",
        (phone, username, email),
    ).fetchone():
        return jsonify({"error": "An account with this phone, username, or email already exists."}), 409

    if not village_id:
        v_row = db.execute("SELECT id FROM villages ORDER BY id LIMIT 1").fetchone()
        village_id = v_row["id"] if v_row else None

    cur = db.execute(
        """
        INSERT INTO users (
            username, phone, email, name, role, village_id, preferred_language, password_hash
        ) VALUES (?, ?, ?, ?, 'executive', ?, 'Malayalam', ?)
        """,
        (username, phone, email, name, int(village_id) if village_id else None, generate_password_hash(password)),
    )
    db.commit()
    row = db.execute(
        "SELECT id, username, phone, email, name, role, created_at FROM users WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return jsonify({"executive": dict(row), "message": "Executive account created successfully."}), 201


@app.get("/api/callcenter/calls/live")
@roles_required("executive", "admin")
def api_callcenter_live_calls():
    """Return waiting and connected calls strictly in FIFO arrival order."""
    db = get_db()
    waiting = _fetch_calls_enriched(
        db,
        where_sql="WHERE c.status = 'ringing'",
        order_sql="c.created_at ASC, c.id ASC",
        limit=50,
    )
    connected = _fetch_calls_enriched(
        db,
        where_sql="WHERE c.status = 'in_progress'",
        order_sql="COALESCE(c.answered_at, c.created_at) ASC, c.id ASC",
        limit=20,
    )
    recent_missed = _fetch_calls_enriched(
        db,
        where_sql="WHERE c.status IN ('missed', 'rejected', 'no_answer', 'callback_requested')",
        order_sql="COALESCE(c.ended_at, c.created_at) DESC, c.id DESC",
        limit=8,
    )
    return jsonify({
        "waiting_calls": waiting,
        "connected_calls": connected,
        "recent_missed_calls": recent_missed,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.get("/api/callcenter/calls")
@roles_required("executive", "admin")
def api_callcenter_list_calls():
    db = get_db()
    status_filter = request.args.get("status", "").strip().lower()
    direction_filter = request.args.get("direction", "").strip().lower()
    query = request.args.get("q", "").strip().lower()

    clauses = []
    params = []
    if status_filter and status_filter != "all":
        clauses.append("c.status = ?")
        params.append(status_filter)
    if direction_filter in ("inbound", "outbound"):
        clauses.append("c.direction = ?")
        params.append(direction_filter)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    calls = _fetch_calls_enriched(db, where_sql=where_sql, params=params, limit=250)
    if query:
        calls = [
            c for c in calls
            if query in (c.get("display_name") or "").lower()
            or query in (c.get("caller_name") or "").lower()
            or query in (c.get("caller_phone") or "").lower()
            or query in (c.get("booking_code") or "").lower()
            or query in (c.get("notes") or "").lower()
        ]
    return jsonify({"calls": calls})


@app.post("/api/callcenter/calls")
@roles_required("executive", "admin")
def api_callcenter_create_call():
    """Log an outbound callback or clearly labeled demo/manual call record."""
    data = request.get_json(silent=True) or {}
    phone = normalize_phone(data.get("phone", ""))
    if not phone or len(phone) < 10:
        return jsonify({"error": "Valid 10-digit phone number is required."}), 400

    direction = str(data.get("direction", "inbound")).lower().strip()
    if direction not in ("inbound", "outbound"):
        direction = "inbound"

    allowed_statuses = {
        "ringing", "in_progress", "completed", "missed",
        "rejected", "no_answer", "busy", "failed", "callback_requested",
    }
    status = str(data.get("status", "ringing")).lower().strip()
    if status not in allowed_statuses:
        status = "ringing"

    tel_status = get_telephony_config_status()
    source = str(data.get("source", "demo")).lower().strip()
    if source == "twilio" and not tel_status["webhooks_ready"]:
        source = "demo"
    if source not in ("twilio", "demo"):
        source = "demo"
    is_simulated = 1 if source == "demo" else 0

    db = get_db()
    farmer = db.execute(
        "SELECT id, name FROM users WHERE phone = ? AND role = 'customer'", (phone,)
    ).fetchone()
    farmer_id = farmer["id"] if farmer else None
    caller_name = str(data.get("caller_name", "")).strip() or (farmer["name"] if farmer else "Unknown Farmer")
    notes = str(data.get("notes", "")).strip()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cur = db.execute(
        """
        INSERT INTO calls (
            direction, farmer_id, caller_phone, caller_name, to_number,
            status, source, is_simulated, handled_by, notes,
            answered_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            direction, farmer_id, phone, caller_name,
            tel_status.get("business_number", ""),
            status, source, is_simulated, g.user["id"], notes,
            now_str if status == "in_progress" else None,
            now_str,
        ),
    )
    db.commit()
    rec = _fetch_calls_enriched(db, where_sql="WHERE c.id = ?", params=[cur.lastrowid], limit=1)
    return jsonify({"call": rec[0] if rec else None, "is_demo": bool(is_simulated)}), 201


@app.patch("/api/callcenter/calls/<int:call_id>")
@roles_required("executive", "admin")
def api_callcenter_update_call(call_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    existing = db.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Call record not found."}), 404

    allowed_statuses = {
        "ringing", "in_progress", "completed", "missed",
        "rejected", "no_answer", "busy", "failed", "callback_requested",
    }
    updates = ["handled_by = ?"]
    params = [g.user["id"]]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if "status" in data:
        new_status = str(data["status"]).lower().strip()
        if new_status not in allowed_statuses:
            return jsonify({"error": "Invalid call status."}), 400
        updates.append("status = ?")
        params.append(new_status)
        if new_status == "in_progress":
            updates.append("answered_at = COALESCE(answered_at, ?)")
            params.append(now_str)
        elif new_status in ("completed", "missed", "rejected", "no_answer", "busy", "failed"):
            updates.append("ended_at = ?")
            params.append(now_str)

    if "duration_seconds" in data:
        try:
            updates.append("duration_seconds = ?")
            params.append(max(0, int(data["duration_seconds"])))
        except (ValueError, TypeError):
            pass

    if "notes" in data:
        updates.append("notes = ?")
        params.append(str(data["notes"]))

    if "caller_name" in data and str(data["caller_name"]).strip():
        updates.append("caller_name = ?")
        params.append(str(data["caller_name"]).strip())

    if "farmer_id" in data and data["farmer_id"]:
        updates.append("farmer_id = ?")
        params.append(int(data["farmer_id"]))

    if "booking_id" in data and data["booking_id"]:
        updates.append("booking_id = ?")
        params.append(int(data["booking_id"]))

    params.append(call_id)
    db.execute(f"UPDATE calls SET {', '.join(updates)} WHERE id = ?", params)
    db.commit()

    rec = _fetch_calls_enriched(db, where_sql="WHERE c.id = ?", params=[call_id], limit=1)
    return jsonify({"call": rec[0] if rec else None})


@app.get("/api/callcenter/farmers/lookup")
@roles_required("executive", "admin")
def api_callcenter_farmer_lookup():
    phone = normalize_phone(request.args.get("phone", ""))
    if len(phone) != 10:
        return jsonify({"error": "Enter a valid 10-digit mobile number."}), 400

    db = get_db()
    farmer = db.execute(
        """
        SELECT u.id, u.name, u.phone, u.role, u.village_id, u.address,
               u.district, u.panchayat, u.pin_code, u.preferred_language,
               u.created_at, v.name AS village_name, v.tehsil
        FROM users u
        LEFT JOIN villages v ON v.id = u.village_id
        WHERE u.phone = ? AND u.role = 'customer'
        LIMIT 1
        """,
        (phone,),
    ).fetchone()

    if not farmer:
        return jsonify({"found": False, "phone": phone, "farmer": None, "bookings": [], "calls": []})

    bookings = [
        dict(r) for r in db.execute(
            """
            SELECT b.id, b.booking_code, b.booking_date, b.end_date, b.start_time, b.end_time,
                   b.crop, b.quantity, b.billing_unit, b.total_amount, b.paid_amount,
                   b.payment_method, b.payment_status, b.status, b.source,
                   st.name_en AS service_name_en, m.unit_code, v.name AS village_name
            FROM bookings b
            JOIN service_types st ON st.id = b.service_type_id
            JOIN machines m ON m.id = b.machine_id
            JOIN villages v ON v.id = b.village_id
            WHERE b.customer_id = ?
            ORDER BY b.booking_date DESC, b.id DESC
            LIMIT 25
            """,
            (farmer["id"],),
        ).fetchall()
    ]
    for b in bookings:
        b["due_amount"] = round(max(0.0, float(b["total_amount"]) - float(b["paid_amount"])), 2)

    recent_calls = _fetch_calls_enriched(
        db, where_sql="WHERE c.caller_phone = ?", params=[phone], limit=10
    )
    return jsonify({
        "found": True,
        "phone": phone,
        "farmer": dict(farmer),
        "bookings": bookings,
        "calls": recent_calls,
    })


@app.post("/api/callcenter/farmers")
@roles_required("executive", "admin")
def api_callcenter_register_farmer():
    """Register a new farmer (or update address) inside the SHARED users table."""
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    phone = normalize_phone(data.get("phone", ""))
    village_id = data.get("village_id")
    address = str(data.get("address", "")).strip()
    district = str(data.get("district", "")).strip()
    panchayat = str(data.get("panchayat", "")).strip()
    pin_code = str(data.get("pin_code", "")).strip()
    preferred_language = str(data.get("preferred_language", "Malayalam")).strip() or "Malayalam"

    if len(name) < 2:
        return jsonify({"error": "Farmer name is required."}), 400
    if len(phone) != 10:
        return jsonify({"error": "Valid 10-digit mobile number is required."}), 400
    if pin_code and not re.match(r"^[0-9]{6}$", pin_code):
        return jsonify({"error": "PIN code must be 6 digits."}), 400
    if not village_id:
        return jsonify({"error": "Please select a village."}), 400

    db = get_db()
    village = db.execute("SELECT id, name FROM villages WHERE id = ?", (int(village_id),)).fetchone()
    if not village:
        return jsonify({"error": "Selected village not found."}), 400

    existing = db.execute("SELECT id, role FROM users WHERE phone = ?", (phone,)).fetchone()
    if existing:
        if existing["role"] != "customer":
            return jsonify({"error": "This phone belongs to a staff account."}), 409
        db.execute(
            """
            UPDATE users
            SET name = ?, village_id = ?, address = ?, district = ?,
                panchayat = ?, pin_code = ?, preferred_language = ?
            WHERE id = ?
            """,
            (name, int(village_id), address, district, panchayat, pin_code, preferred_language, existing["id"]),
        )
        farmer_id = existing["id"]
        created = False
    else:
        default_pass = str(data.get("password") or phone[-4:]).strip()
        if len(default_pass) < 4:
            default_pass = "1234"
        cur = db.execute(
            """
            INSERT INTO users (
                username, phone, name, role, village_id,
                address, district, panchayat, pin_code, preferred_language, password_hash
            ) VALUES (NULL, ?, ?, 'customer', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                phone, name, int(village_id),
                address, district, panchayat, pin_code, preferred_language,
                generate_password_hash(default_pass),
            ),
        )
        farmer_id = cur.lastrowid
        created = True

    # Link any unlinked call records for this phone number
    db.execute(
        "UPDATE calls SET farmer_id = ?, caller_name = ? WHERE caller_phone = ? AND (farmer_id IS NULL OR caller_name = 'Unknown Farmer')",
        (farmer_id, name, phone),
    )
    db.commit()

    row = db.execute(
        """
        SELECT u.id, u.name, u.phone, u.role, u.village_id, u.address,
               u.district, u.panchayat, u.pin_code, u.preferred_language,
               v.name AS village_name, v.tehsil
        FROM users u
        LEFT JOIN villages v ON v.id = u.village_id
        WHERE u.id = ?
        """,
        (farmer_id,),
    ).fetchone()
    return jsonify({
        "created": created,
        "farmer": dict(row),
        "message": "Farmer registered in shared database." if created else "Farmer profile updated.",
    }), (201 if created else 200)


@app.post("/api/callcenter/bookings")
@roles_required("executive", "admin")
def api_callcenter_create_booking():
    """Create a booking through the Call Center using the EXACT shared booking engine & tables."""
    data = request.get_json(silent=True) or {}
    db = get_db()

    service_code = str(data.get("service_code", "")).strip()
    booking_date = str(data.get("booking_date", "")).strip()
    start_time = str(data.get("start_time", "07:00")).strip()
    crop = str(data.get("crop", "Wheat")).strip()
    payment_method = str(data.get("payment_method", "COD")).upper().strip()
    field_notes = str(data.get("field_notes", "")).strip()
    address = str(data.get("address", "")).strip()
    district = str(data.get("district", "")).strip()
    panchayat = str(data.get("panchayat", "")).strip()
    pin_code = str(data.get("pin_code", "")).strip()
    tool_category = data.get("tool_category") or None
    pref_machine_id = data.get("machine_id") or None
    pref_operator_id = data.get("operator_id") or None
    req_hours = data.get("requested_hours") or None
    call_id = int(data["call_id"]) if data.get("call_id") else None
    sms_consent = bool(data.get("sms_consent", False))
    whatsapp_consent = bool(data.get("whatsapp_consent", False))

    farmer_name = str(data.get("farmer_name", "")).strip()
    farmer_phone = normalize_phone(data.get("farmer_phone", ""))
    village_id = data.get("village_id")

    if len(farmer_name) < 2:
        return jsonify({"error": "Farmer name is required."}), 400
    if len(farmer_phone) != 10:
        return jsonify({"error": "Valid 10-digit contact number is required."}), 400
    if pin_code and not re.match(r"^[0-9]{6}$", pin_code):
        return jsonify({"error": "PIN code must be 6 digits."}), 400
    if not village_id:
        return jsonify({"error": "Please select a village."}), 400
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

    service = db.execute("SELECT * FROM service_types WHERE code = ?", (service_code,)).fetchone()
    if not service:
        return jsonify({"error": "Invalid equipment service selected."}), 400

    village = db.execute("SELECT * FROM villages WHERE id = ?", (int(village_id),)).fetchone()
    if not village:
        return jsonify({"error": "Invalid village selected."}), 400

    past_err = validate_not_past(booking_date, start_time, service["pricing_unit"])
    if past_err:
        return jsonify({"error": past_err}), 400

    if service["pricing_unit"] == "acre" and land_acres <= 0:
        land_acres = quantity
    if land_acres <= 0:
        land_acres = 1.0

    # Find or create farmer inside shared users table
    try:
        db.execute("BEGIN IMMEDIATE")

        farmer_row = db.execute(
            "SELECT id, role FROM users WHERE phone = ?", (farmer_phone,)
        ).fetchone()
        if farmer_row:
            customer_id = farmer_row["id"]
            if farmer_row["role"] == "customer":
                db.execute(
                    """
                    UPDATE users
                    SET name = ?, village_id = ?,
                        address = CASE WHEN ? != '' THEN ? ELSE address END,
                        district = CASE WHEN ? != '' THEN ? ELSE district END,
                        panchayat = CASE WHEN ? != '' THEN ? ELSE panchayat END,
                        pin_code = CASE WHEN ? != '' THEN ? ELSE pin_code END,
                        sms_consent = ?,
                        whatsapp_consent = ?
                    WHERE id = ?
                    """,
                    (
                        farmer_name, village["id"], address, address, district, district,
                        panchayat, panchayat, pin_code, pin_code,
                        1 if sms_consent else 0, 1 if whatsapp_consent else 0, customer_id,
                    ),
                )
        else:
            cur_u = db.execute(
                """
                INSERT INTO users (
                    username, phone, name, role, village_id,
                    address, district, panchayat, pin_code, preferred_language,
                    sms_consent, whatsapp_consent, password_hash
                ) VALUES (NULL, ?, ?, 'customer', ?, ?, ?, ?, ?, 'Malayalam', ?, ?, ?)
                """,
                (
                    farmer_phone, farmer_name, village["id"],
                    address, district, panchayat, pin_code,
                    1 if sms_consent else 0, 1 if whatsapp_consent else 0,
                    generate_password_hash(farmer_phone[-4:]),
                ),
            )
            customer_id = cur_u.lastrowid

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
        unit = pricing["billing_unit"]

        hours_logged = quantity if unit == "hour" else (check["duration_hours"] if unit == "acre" else 0.0)
        acres_logged = quantity if unit == "acre" else land_acres
        days_logged = quantity if unit == "day" else 0.0

        cur = db.execute(
            """
            INSERT INTO bookings (
                booking_code, customer_id, farmer_name, farmer_phone, village_id,
                crop, season, land_acres, service_type_id, machine_id,
                coupled_tractor_id, operator_id, booking_date, end_date,
                start_time, end_time, duration_hours, billing_unit, quantity,
                hours_logged, acres_logged, days_logged, rate, subtotal,
                deposit_amount, total_amount, payment_method, payment_status,
                paid_amount, upi_ref, status, field_notes,
                address, district, panchayat, pin_code, source, call_id,
                sms_consent, whatsapp_consent
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unpaid', 0, '', 'confirmed', ?, ?, ?, ?, ?, 'callcenter', ?, ?, ?)
            """,
            (
                booking_code, customer_id, farmer_name, farmer_phone, village["id"],
                crop, season, land_acres, service["id"], selected_machine["id"],
                selected_tractor["id"] if selected_tractor else None,
                selected_operator["id"] if selected_operator else None,
                booking_date, check["end_date"], check["start_time"], check["end_time"],
                check["duration_hours"], unit, quantity,
                hours_logged, acres_logged, days_logged,
                pricing["rate"], pricing["subtotal"], pricing["deposit_amount"], pricing["total_amount"],
                payment_method, field_notes,
                address, district, panchayat, pin_code, call_id,
                1 if sms_consent else 0, 1 if whatsapp_consent else 0,
            ),
        )
        booking_id = cur.lastrowid

        if call_id:
            db.execute(
                """
                UPDATE calls
                SET booking_id = ?, farmer_id = ?, caller_name = ?, handled_by = ?
                WHERE id = ?
                """,
                (booking_id, customer_id, farmer_name, g.user["id"], call_id),
            )

        full_booking = fetch_full_booking(db, booking_id)
        hindi_msg = build_booking_confirmation_hindi(full_booking)
        src_lang = detect_source_language(full_booking)
        db.commit()
    except Exception:
        db.rollback()
        raise

    # Automatically dispatch BOTH SMS & WhatsApp independently after booking commit
    notifications = send_booking_notifications(
        db,
        booking_id,
        sms_consent=sms_consent,
        whatsapp_consent=whatsapp_consent,
        sms_callback_url=_absolute_callback_url("/webhooks/twilio/sms-status"),
    )
    full_booking = fetch_full_booking(db, booking_id)

    return jsonify({
        "booking": full_booking,
        "notifications": notifications,
        "sms_preview": {
            "booking_id": booking_id,
            "booking_code": full_booking["booking_code"],
            "farmer_name": farmer_name,
            "phone": farmer_phone,
            "message_hindi": hindi_msg,
            "source_language": src_lang,
            "target_language": "Hindi",
        },
        "message": f"Booking {full_booking['booking_code']} saved to shared database.",
    }), 201


@app.post("/api/callcenter/sms/preview")
@roles_required("executive", "admin")
def api_callcenter_sms_preview():
    data = request.get_json(silent=True) or {}
    booking_id = data.get("booking_id")
    if not booking_id:
        return jsonify({"error": "booking_id is required."}), 400
    db = get_db()
    booking = fetch_full_booking(db, int(booking_id))
    if not booking:
        return jsonify({"error": "Booking not found."}), 404
    return jsonify({
        "booking_id": booking["id"],
        "booking_code": booking["booking_code"],
        "farmer_name": booking["farmer_name"],
        "phone": booking["farmer_phone"],
        "message_hindi": build_booking_confirmation_hindi(booking),
        "source_language": detect_source_language(booking),
        "target_language": "Hindi",
        "gateway": get_sms_gateway_status(),
    })


@app.post("/api/callcenter/sms/send")
@roles_required("executive", "admin")
def api_callcenter_sms_send():
    """Approve & send Hindi SMS via live gateway. Reports 'not_sent' honestly if unconfigured."""
    data = request.get_json(silent=True) or {}
    booking_id = data.get("booking_id")
    custom_message = str(data.get("message_hindi", "")).strip()

    db = get_db()
    booking = fetch_full_booking(db, int(booking_id)) if booking_id else None
    if booking_id and not booking:
        return jsonify({"error": "Booking not found."}), 404

    if booking:
        phone = booking["farmer_phone"]
        name = booking["farmer_name"]
        recipient_user_id = booking["customer_id"]
        src_lang = detect_source_language(booking)
        message_hindi = custom_message or build_booking_confirmation_hindi(booking)
    else:
        phone = normalize_phone(data.get("phone", ""))
        name = str(data.get("farmer_name", "")).strip()
        recipient_user_id = None
        src_lang = str(data.get("source_language", "Malayalam")).strip() or "Malayalam"
        message_hindi = custom_message

    if len(phone) != 10:
        return jsonify({"error": "Valid 10-digit farmer mobile number is required."}), 400
    if not message_hindi:
        return jsonify({"error": "SMS message text cannot be empty."}), 400

    callback_url = _absolute_callback_url("/webhooks/twilio/sms-status")
    sms_rec = dispatch_hindi_sms(
        db,
        phone=phone,
        name=name,
        message_hindi=message_hindi,
        message_type="booking_confirmation",
        booking_id=booking["id"] if booking else None,
        recipient_user_id=recipient_user_id,
        source_language=src_lang,
        status_callback_url=callback_url,
        strict_real=True,
    )
    if booking and sms_rec["status"] in ("sent", "queued", "delivered"):
        db.execute(
            "UPDATE bookings SET sms_sent_at = datetime('now', 'localtime') WHERE id = ?",
            (booking["id"],),
        )
    db.commit()

    ok = sms_rec["status"] in ("sent", "queued", "delivered")
    return jsonify({
        "sms": sms_rec,
        "status": sms_rec["status"],
        "error": sms_rec.get("error_message") or None,
    }), (200 if ok else 400)


@app.post("/api/callcenter/sms/<int:sms_id>/resend")
@roles_required("executive", "admin")
def api_callcenter_sms_resend(sms_id: int):
    db = get_db()
    row = db.execute("SELECT * FROM sms_messages WHERE id = ?", (sms_id,)).fetchone()
    if not row:
        return jsonify({"error": "SMS record not found."}), 404

    callback_url = _absolute_callback_url("/webhooks/twilio/sms-status")
    sms_rec = dispatch_hindi_sms(
        db,
        phone=row["recipient_phone"],
        name=row["recipient_name"],
        message_hindi=row["message_hindi"],
        message_type=row["message_type"],
        booking_id=row["booking_id"],
        recipient_user_id=row["recipient_user_id"],
        source_language=row["source_language"] if "source_language" in row.keys() else "English/Hindi",
        status_callback_url=callback_url,
        strict_real=True,
    )
    db.commit()
    ok = sms_rec["status"] in ("sent", "queued", "delivered")
    return jsonify({
        "sms": sms_rec,
        "status": sms_rec["status"],
        "error": sms_rec.get("error_message") or None,
    }), (200 if ok else 400)


# ---------------------------------------------------------------------------
# Twilio Cloud Telephony Endpoints & Signed Webhooks
# ---------------------------------------------------------------------------

@app.get("/api/telephony/token")
@roles_required("executive", "admin")
def api_telephony_token():
    payload, error = generate_voice_access_token()
    if error:
        return jsonify({"error": error, "config": get_telephony_config_status()}), 400
    return jsonify(payload)


@app.post("/api/telephony/calls/<call_sid>/end")
@roles_required("executive", "admin")
def api_telephony_end_call(call_sid: str):
    ok, result = end_twilio_call(call_sid)
    if not ok:
        return jsonify({"error": result}), 400
    db = get_db()
    db.execute(
        "UPDATE calls SET status = 'completed', ended_at = datetime('now', 'localtime'), handled_by = ? WHERE call_sid = ?",
        (g.user["id"], call_sid),
    )
    db.commit()
    return jsonify({"message": "Call ended", "status": result})


@app.post("/webhooks/twilio/voice")
def twilio_voice_webhook():
    form_data = request.form.to_dict()
    signature = request.headers.get("X-Twilio-Signature", "")
    if not verify_twilio_signature(_public_request_url(), form_data, signature):
        return Response("Invalid Twilio signature", status=403)

    call_sid = form_data.get("CallSid", "").strip()
    from_number = form_data.get("From", "").strip()
    to_number = form_data.get("To", "").strip()
    phone = normalize_phone(from_number) or from_number

    db = get_db()
    farmer = db.execute(
        "SELECT id, name FROM users WHERE phone = ? AND role = 'customer'", (phone,)
    ).fetchone()
    farmer_id = farmer["id"] if farmer else None
    caller_name = farmer["name"] if farmer else "Unknown Farmer"

    existing = db.execute("SELECT id FROM calls WHERE call_sid = ?", (call_sid,)).fetchone() if call_sid else None
    if not existing:
        db.execute(
            """
            INSERT INTO calls (
                call_sid, direction, farmer_id, caller_phone, caller_name,
                to_number, status, source, is_simulated, duration_seconds
            ) VALUES (?, 'inbound', ?, ?, ?, ?, 'ringing', 'twilio', 0, 0)
            """,
            (call_sid or None, farmer_id, phone, caller_name, to_number),
        )
        db.commit()

    tel_status = get_telephony_config_status()
    if not tel_status["webhooks_ready"]:
        return Response(build_reject_twiml(), mimetype="text/xml")

    dial_status_url = _absolute_callback_url("/webhooks/twilio/dial-status")
    twiml = build_incoming_call_twiml(
        client_identity=tel_status["client_identity"],
        dial_status_url=dial_status_url,
    )
    return Response(twiml, mimetype="text/xml")


@app.post("/webhooks/twilio/dial-status")
def twilio_dial_status_webhook():
    form_data = request.form.to_dict()
    signature = request.headers.get("X-Twilio-Signature", "")
    if not verify_twilio_signature(_public_request_url(), form_data, signature):
        return Response("Invalid Twilio signature", status=403)

    call_sid = form_data.get("CallSid", "").strip()
    dial_status = form_data.get("DialCallStatus", "").lower()
    duration = int(form_data.get("DialCallDuration") or form_data.get("CallDuration") or 0)
    status_map = {
        "completed": "completed",
        "answered": "completed",
        "no-answer": "missed",
        "busy": "busy",
        "failed": "failed",
        "canceled": "missed",
    }
    mapped = status_map.get(dial_status, "completed")
    if call_sid:
        db = get_db()
        db.execute(
            "UPDATE calls SET status = ?, duration_seconds = ?, ended_at = datetime('now', 'localtime') WHERE call_sid = ?",
            (mapped, duration, call_sid),
        )
        db.commit()
    return Response('<?xml version="1.0" encoding="UTF-8"?><Response/>', mimetype="text/xml")


@app.post("/webhooks/twilio/sms-status")
def twilio_sms_status_webhook():
    form_data = request.form.to_dict()
    signature = request.headers.get("X-Twilio-Signature", "")
    if not verify_twilio_signature(_public_request_url(), form_data, signature):
        return Response("Invalid Twilio signature", status=403)

    message_sid = form_data.get("MessageSid", "").strip()
    raw_status = form_data.get("MessageStatus", "").lower()
    error_code = form_data.get("ErrorCode", "").strip()
    status_map = {
        "queued": "queued",
        "accepted": "queued",
        "sending": "queued",
        "sent": "sent",
        "delivered": "delivered",
        "undelivered": "undelivered",
        "failed": "failed",
    }
    mapped = status_map.get(raw_status, "queued")
    if message_sid:
        db = get_db()
        err = f"Twilio error code: {error_code}" if error_code else ""
        db.execute(
            """
            UPDATE sms_messages
            SET status = ?,
                error_message = CASE WHEN ? != '' THEN ? ELSE error_message END,
                updated_at = datetime('now', 'localtime')
            WHERE provider_ref = ?
            """,
            (mapped, err, err, message_sid),
        )
        db.execute(
            """
            UPDATE notifications
            SET delivery_status = ?,
                error_details = CASE WHEN ? != '' THEN ? ELSE error_details END,
                updated_at = datetime('now', 'localtime')
            WHERE provider_message_id = ? AND channel = 'sms'
            """,
            (mapped, err, err, message_sid),
        )
        db.commit()
    return ("", 204)


@app.get("/api/bookings/<int:booking_id>/notifications")
@login_required
def api_booking_notifications(booking_id: int):
    db = get_db()
    booking = db.execute("SELECT id, customer_id FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not booking:
        return jsonify({"error": "Booking not found."}), 404
    if g.user["role"] == "customer" and booking["customer_id"] != g.user["id"]:
        return jsonify({"error": "Access denied."}), 403
    return jsonify({
        "booking_id": booking_id,
        "notifications": get_booking_notifications(db, booking_id),
    })


@app.post("/api/bookings/<int:booking_id>/notifications/<channel>/retry")
@login_required
def api_retry_booking_notification(booking_id: int, channel: str):
    if channel not in ("sms", "whatsapp"):
        return jsonify({"error": "Channel must be 'sms' or 'whatsapp'."}), 400
    db = get_db()
    booking = db.execute("SELECT id, customer_id FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not booking:
        return jsonify({"error": "Booking not found."}), 404
    if g.user["role"] == "customer" and booking["customer_id"] != g.user["id"]:
        return jsonify({"error": "Access denied."}), 403

    row, did_attempt = retry_booking_notification(
        db,
        booking_id,
        channel,
        sms_callback_url=_absolute_callback_url("/webhooks/twilio/sms-status"),
    )
    return jsonify({
        "notification": row,
        "retried": did_attempt,
        "message": (
            f"{channel.upper()} already {row['delivery_status']} — duplicate send prevented."
            if not did_attempt
            else f"{channel.upper()} retry status: {row['delivery_status']}"
        ),
    })


@app.route("/webhooks/whatsapp/status", methods=["GET", "POST"])
def whatsapp_status_webhook():
    """Official Meta WhatsApp Business Cloud API webhook for verification & delivery/read status."""
    if request.method == "GET":
        verify_token = os.environ.get("META_WHATSAPP_VERIFY_TOKEN", "").strip()
        mode = request.args.get("hub.mode", "")
        token = request.args.get("hub.verify_token", "")
        challenge = request.args.get("hub.challenge", "")
        if mode == "subscribe" and verify_token and hmac.compare_digest(token, verify_token):
            return Response(challenge, status=200, mimetype="text/plain")
        return Response("Forbidden", status=403)

    app_secret = os.environ.get("META_APP_SECRET", "").strip()
    if app_secret:
        sig_header = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), request.get_data(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig_header, expected):
            return Response("Invalid signature", status=403)

    payload = request.get_json(silent=True) or {}
    db = get_db()
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for st in value.get("statuses") or []:
                wa_id = str(st.get("id", "")).strip()
                raw_status = str(st.get("status", "")).lower().strip()
                if not wa_id or raw_status not in ("sent", "delivered", "read", "failed"):
                    continue
                err_txt = ""
                if raw_status == "failed" and st.get("errors"):
                    err_txt = str(st["errors"][0].get("title") or st["errors"][0].get("message") or "Delivery failed")
                db.execute(
                    """
                    UPDATE notifications
                    SET delivery_status = ?,
                        error_details = CASE WHEN ? != '' THEN ? ELSE error_details END,
                        updated_at = datetime('now', 'localtime')
                    WHERE provider_message_id = ? AND channel = 'whatsapp'
                    """,
                    (raw_status, err_txt, err_txt, wa_id),
                )
    db.commit()
    return ("", 200)


if __name__ == "__main__":
    app.run(debug=True, port=5001)