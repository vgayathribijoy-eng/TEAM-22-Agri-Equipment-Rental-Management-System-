import os
import re
from datetime import datetime, timedelta
from flask import Flask, Response, jsonify, render_template, request

from database import format_booking_code, get_db, init_db, upsert_farmer
from services.sms_service import (
    build_hindi_booking_sms,
    get_sms_config_status,
    normalize_indian_phone,
    send_sms,
)
from services.telephony_service import (
    build_incoming_call_twiml,
    build_reject_twiml,
    end_twilio_call,
    generate_voice_access_token,
    get_telephony_config_status,
    verify_twilio_signature,
)


def _load_env_file():
    """Load .env using python-dotenv if available, otherwise simple stdlib fallback."""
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
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY", "dhartiflow-dev-secret-change-me")

init_db()


# ------------------------------------------------------------------------------
# Validation & Calculation Helpers
# ------------------------------------------------------------------------------

PHONE_RE = re.compile(r"^[0-9]{10}$")
PIN_RE = re.compile(r"^[0-9]{6}$")
ALLOWED_BOOKING_STATUSES = {"Pending", "Confirmed", "In Progress", "Completed", "Cancelled"}


def _parse_iso_date(value: str, field_label: str) -> str:
    raw = str(value or "").strip()
    try:
        dt = datetime.strptime(raw, "%Y-%m-%d")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError(f"Invalid {field_label}. Expected YYYY-MM-DD format.")


def _calculate_end_date(start_date: str, number_of_days: int) -> str:
    dt = datetime.strptime(start_date, "%Y-%m-%d")
    end_dt = dt + timedelta(days=max(1, int(number_of_days)) - 1)
    return end_dt.strftime("%Y-%m-%d")


def _validate_booking_payload(db, data: dict, exclude_booking_id: int | None = None):
    """Validate booking fields & compute authoritative pricing and dates on backend."""
    name = str(data.get("name", "")).strip()
    phone = normalize_indian_phone(data.get("phone", ""))
    address = str(data.get("address", "")).strip()
    district = str(data.get("district", "")).strip()
    panchayat = str(data.get("panchayat", "")).strip()
    village = str(data.get("village", "")).strip()
    pin_code = str(data.get("pin_code", "")).strip()
    equipment_name = str(data.get("equipment", "")).strip()
    notes = str(data.get("notes", "")).strip()
    preferred_language = str(data.get("preferred_language", "Malayalam")).strip() or "Malayalam"
    status = str(data.get("status", "Pending")).strip() or "Pending"

    if status not in ALLOWED_BOOKING_STATUSES:
        status = "Pending"

    missing = []
    if not name:
        missing.append("Farmer Name")
    if not phone:
        missing.append("Contact Number")
    if not address:
        missing.append("Complete Address")
    if not district:
        missing.append("District")
    if not panchayat:
        missing.append("Panchayat")
    if not village:
        missing.append("Village")
    if not pin_code:
        missing.append("PIN Code")
    if not equipment_name:
        missing.append("Equipment Required")
    if missing:
        raise ValueError(f"Missing required field(s): {', '.join(missing)}")

    if not PHONE_RE.match(phone):
        raise ValueError("Contact Number must be a valid 10-digit Indian mobile number.")

    if not PIN_RE.match(pin_code):
        raise ValueError("PIN Code must be a valid 6-digit number.")

    start_raw = data.get("start_date") or data.get("date")
    if not start_raw:
        raise ValueError("Rental Start Date is required.")
    start_date = _parse_iso_date(start_raw, "Rental Start Date")

    booking_date_raw = data.get("booking_date") or datetime.now().strftime("%Y-%m-%d")
    booking_date = _parse_iso_date(booking_date_raw, "Booking Date")

    try:
        number_of_days = int(data.get("number_of_days") or 1)
    except (TypeError, ValueError):
        raise ValueError("Number of Days Required must be a whole number.")
    if number_of_days < 1 or number_of_days > 365:
        raise ValueError("Number of Days Required must be between 1 and 365.")

    try:
        acres = float(data.get("acres") or 0)
    except (TypeError, ValueError):
        acres = 0.0
    if acres < 0:
        raise ValueError("Land area cannot be negative.")

    eq_row = db.execute(
        "SELECT name, daily_rate FROM equipment WHERE name = ? AND active = 1",
        (equipment_name,),
    ).fetchone()
    if not eq_row:
        raise ValueError(f"Unknown or inactive equipment: {equipment_name}")

    daily_rate = float(eq_row["daily_rate"])
    end_date = _calculate_end_date(start_date, number_of_days)
    total_amount = round(daily_rate * number_of_days, 2)

    # Duplicate booking check (same phone, same equipment, overlapping active dates)
    dup_sql = """
        SELECT id, booking_code, start_date, end_date
        FROM bookings
        WHERE phone = ?
          AND equipment = ?
          AND status != 'Cancelled'
          AND COALESCE(start_date, date) <= ?
          AND COALESCE(end_date, start_date, date) >= ?
    """
    params = [phone, equipment_name, end_date, start_date]
    if exclude_booking_id is not None:
        dup_sql += " AND id != ?"
        params.append(exclude_booking_id)

    duplicate = db.execute(dup_sql, params).fetchone()
    if duplicate:
        dup_code = duplicate["booking_code"] or format_booking_code(duplicate["id"])
        raise ValueError(
            f"Duplicate booking detected: {dup_code} already books {equipment_name} "
            f"for this phone from {duplicate['start_date']} to {duplicate['end_date']}."
        )

    call_id = data.get("call_id")
    if call_id in ("", None):
        call_id = None
    else:
        try:
            call_id = int(call_id)
        except (TypeError, ValueError):
            call_id = None

    return {
        "name": name,
        "phone": phone,
        "address": address,
        "district": district,
        "panchayat": panchayat,
        "village": village,
        "pin_code": pin_code,
        "equipment": eq_row["name"],
        "acres": acres,
        "start_date": start_date,
        "end_date": end_date,
        "booking_date": booking_date,
        "number_of_days": number_of_days,
        "daily_rate": daily_rate,
        "total_amount": total_amount,
        "notes": notes,
        "preferred_language": preferred_language,
        "status": status,
        "call_id": call_id,
    }


def _public_request_url() -> str:
    """Resolve the public HTTPS URL used for Twilio signature validation."""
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


def _row_to_booking_dict(row) -> dict:
    item = dict(row)
    item["booking_code"] = item.get("booking_code") or format_booking_code(item["id"])
    item["start_date"] = item.get("start_date") or item.get("date")
    item["end_date"] = item.get("end_date") or item["start_date"]
    item["booking_date"] = item.get("booking_date") or (
        str(item.get("created_at") or "")[:10]
    )
    item["number_of_days"] = int(item.get("number_of_days") or 1)
    item["daily_rate"] = float(item.get("daily_rate") or 0)
    item["total_amount"] = float(item.get("total_amount") or 0)
    return item


# ------------------------------------------------------------------------------
# HTML Pages
# ------------------------------------------------------------------------------

@app.route("/")
def executive():
    return render_template("executive.html")


@app.route("/callcenter")
@app.route("/incoming-calls/<category>")
def incoming_calls_page(category="all"):
    categories = {
        "all": ("All Incoming Calls", None),
        "new": ("New / Unanswered Calls", ("New", "Ringing", "Unanswered", "In Progress")),
        "missed": ("Missed Calls", ("Missed", "No Answer", "Rejected", "Busy")),
        "callbacks": ("Callback Requests", ("Callback", "Callback Requested")),
    }

    if category not in categories:
        category = "all"

    title, statuses = categories[category]

    db = get_db()
    try:
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            records = db.execute(
                f"SELECT * FROM calls WHERE status IN ({placeholders}) ORDER BY id DESC",
                statuses,
            ).fetchall()
        else:
            records = db.execute(
                "SELECT * FROM calls ORDER BY id DESC"
            ).fetchall()
    finally:
        db.close()

    return render_template(
        "callcenter.html",
        incoming_page=title,
        active_category=category,
        calls=[dict(row) for row in records],
    )


# ------------------------------------------------------------------------------
# Configuration, Equipment & Stats APIs
# ------------------------------------------------------------------------------

@app.route("/api/config/status")
def config_status():
    return jsonify({
        "telephony": get_telephony_config_status(),
        "sms": get_sms_config_status(),
        "public_base_url_set": bool(os.environ.get("PUBLIC_BASE_URL", "").strip()),
    })


@app.route("/api/equipment")
def equipment_list():
    db = get_db()
    try:
        rows = db.execute(
            "SELECT id, name, name_hi, daily_rate, description FROM equipment WHERE active = 1 ORDER BY name"
        ).fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        db.close()


@app.route("/api/stats")
def stats():
    db = get_db()
    try:
        total_calls = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        real_calls = db.execute("SELECT COUNT(*) FROM calls WHERE COALESCE(is_simulated, 1) = 0").fetchone()[0]
        missed_calls = db.execute(
            "SELECT COUNT(*) FROM calls WHERE status IN ('Missed', 'No Answer', 'Rejected')"
        ).fetchone()[0]
        total_bookings = db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
        total_farmers = db.execute("SELECT COUNT(*) FROM farmers").fetchone()[0]
        sms_sent = db.execute(
            "SELECT COUNT(*) FROM sms_messages WHERE delivery_status IN ('sent', 'delivered', 'queued')"
        ).fetchone()[0]
        sms_failed = db.execute(
            "SELECT COUNT(*) FROM sms_messages WHERE delivery_status IN ('failed', 'undelivered')"
        ).fetchone()[0]
        total_revenue = db.execute(
            "SELECT COALESCE(SUM(total_amount), 0) FROM bookings WHERE status != 'Cancelled'"
        ).fetchone()[0]
    finally:
        db.close()

    return jsonify({
        "total_calls": total_calls,
        "real_calls": real_calls,
        "missed_calls": missed_calls,
        "total_bookings": total_bookings,
        "total_farmers": total_farmers,
        "sms_sent": sms_sent,
        "sms_failed": sms_failed,
        "total_revenue": round(float(total_revenue or 0), 2),
    })


# ------------------------------------------------------------------------------
# Bookings API (Create, List, Edit/Update)
# ------------------------------------------------------------------------------

@app.route("/api/bookings", methods=["GET", "POST"])
def bookings():
    db = get_db()
    try:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            try:
                clean = _validate_booking_payload(db, data)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

            now = datetime.now().isoformat(timespec="seconds")
            farmer_id = upsert_farmer(db, clean)

            cursor = db.execute(
                """
                INSERT INTO bookings (
                    farmer_id, name, phone, address, district, panchayat, village,
                    pin_code, equipment, acres, date, start_date, end_date,
                    number_of_days, booking_date, daily_rate, total_amount,
                    notes, status, call_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    farmer_id,
                    clean["name"],
                    clean["phone"],
                    clean["address"],
                    clean["district"],
                    clean["panchayat"],
                    clean["village"],
                    clean["pin_code"],
                    clean["equipment"],
                    clean["acres"],
                    clean["start_date"],
                    clean["start_date"],
                    clean["end_date"],
                    clean["number_of_days"],
                    clean["booking_date"],
                    clean["daily_rate"],
                    clean["total_amount"],
                    clean["notes"],
                    clean["status"],
                    clean["call_id"],
                    now,
                    now,
                ),
            )
            booking_id = cursor.lastrowid
            booking_code = format_booking_code(booking_id)
            db.execute(
                "UPDATE bookings SET booking_code = ? WHERE id = ?",
                (booking_code, booking_id),
            )

            # Attach caller's name back to the call record if booked during a call
            if clean["call_id"]:
                db.execute(
                    "UPDATE calls SET name = ? WHERE id = ? AND (name IS NULL OR name = '' OR name = 'Unknown Farmer')",
                    (clean["name"], clean["call_id"]),
                )

            db.commit()

            saved_row = db.execute(
                "SELECT * FROM bookings WHERE id = ?", (booking_id,)
            ).fetchone()
            saved = _row_to_booking_dict(saved_row)
            sms_text, source_lang = build_hindi_booking_sms(saved)

            return jsonify({
                "message": "Booking saved successfully",
                "booking_id": booking_id,
                "booking_code": booking_code,
                "booking": saved,
                "sms_preview": {
                    "message_text": sms_text,
                    "source_language": source_lang,
                    "target_language": "Hindi",
                },
            }), 201

        query = request.args.get("q", "").strip().lower()
        rows = db.execute("SELECT * FROM bookings ORDER BY id DESC").fetchall()
        result = [_row_to_booking_dict(r) for r in rows]
        if query:
            result = [
                b for b in result
                if query in (b.get("name") or "").lower()
                or query in (b.get("phone") or "").lower()
                or query in (b.get("booking_code") or "").lower()
                or query in (b.get("village") or "").lower()
                or query in (b.get("district") or "").lower()
            ]
        return jsonify(result)
    finally:
        db.close()


@app.route("/api/bookings/<int:booking_id>", methods=["GET", "PUT"])
def booking_detail(booking_id):
    db = get_db()
    try:
        existing = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Booking not found"}), 404

        if request.method == "GET":
            return jsonify(_row_to_booking_dict(existing))

        data = request.get_json(silent=True) or {}
        try:
            clean = _validate_booking_payload(db, data, exclude_booking_id=booking_id)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        now = datetime.now().isoformat(timespec="seconds")
        farmer_id = upsert_farmer(db, clean)

        db.execute(
            """
            UPDATE bookings
            SET farmer_id = ?,
                name = ?,
                phone = ?,
                address = ?,
                district = ?,
                panchayat = ?,
                village = ?,
                pin_code = ?,
                equipment = ?,
                acres = ?,
                date = ?,
                start_date = ?,
                end_date = ?,
                number_of_days = ?,
                booking_date = ?,
                daily_rate = ?,
                total_amount = ?,
                notes = ?,
                status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                farmer_id,
                clean["name"],
                clean["phone"],
                clean["address"],
                clean["district"],
                clean["panchayat"],
                clean["village"],
                clean["pin_code"],
                clean["equipment"],
                clean["acres"],
                clean["start_date"],
                clean["start_date"],
                clean["end_date"],
                clean["number_of_days"],
                clean["booking_date"],
                clean["daily_rate"],
                clean["total_amount"],
                clean["notes"],
                clean["status"],
                now,
                booking_id,
            ),
        )
        db.commit()

        updated_row = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        updated = _row_to_booking_dict(updated_row)
        sms_text, source_lang = build_hindi_booking_sms(updated)
        return jsonify({
            "message": "Booking updated successfully",
            "booking": updated,
            "sms_preview": {
                "message_text": sms_text,
                "source_language": source_lang,
                "target_language": "Hindi",
            },
        })
    finally:
        db.close()


# ------------------------------------------------------------------------------
# Farmers Directory API
# ------------------------------------------------------------------------------

@app.route("/api/farmers")
def farmers_list():
    db = get_db()
    try:
        rows = db.execute(
            """
            SELECT f.*,
                   COUNT(b.id) AS total_bookings,
                   COALESCE(SUM(CASE WHEN b.status != 'Cancelled' THEN b.total_amount ELSE 0 END), 0) AS total_spent,
                   MAX(COALESCE(b.start_date, b.date)) AS last_booking_date
            FROM farmers f
            LEFT JOIN bookings b ON b.farmer_id = f.id
            GROUP BY f.id
            ORDER BY f.updated_at DESC, f.id DESC
            """
        ).fetchall()

        query = request.args.get("q", "").strip().lower()
        result = [dict(r) for r in rows]
        if query:
            result = [
                f for f in result
                if query in (f.get("name") or "").lower()
                or query in (f.get("phone") or "").lower()
                or query in (f.get("district") or "").lower()
                or query in (f.get("panchayat") or "").lower()
                or query in (f.get("village") or "").lower()
            ]
        return jsonify(result)
    finally:
        db.close()


# ------------------------------------------------------------------------------
# Calls API (Real + Clearly Marked Test Simulation)
# ------------------------------------------------------------------------------

@app.route("/api/calls", methods=["GET", "POST"])
def calls():
    db = get_db()
    try:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            source = str(data.get("source", "simulation")).strip().lower()
            if source not in ("twilio", "simulation"):
                source = "simulation"
            is_simulated = 0 if source == "twilio" else 1
            now = datetime.now().isoformat(timespec="seconds")
            status = str(data.get("status", "Missed")).strip() or "Missed"

            cursor = db.execute(
                """
                INSERT INTO calls (
                    phone, name, status, call_sid, direction, to_number,
                    source, is_simulated, duration_seconds, answered_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    normalize_indian_phone(data.get("phone", "")) or str(data.get("phone", "")).strip(),
                    str(data.get("name", "Unknown Farmer")).strip() or "Unknown Farmer",
                    status,
                    str(data.get("call_sid", "")).strip() or None,
                    str(data.get("direction", "inbound")).strip(),
                    str(data.get("to_number", "")).strip(),
                    source,
                    is_simulated,
                    int(data.get("duration_seconds") or 0),
                    now if status == "In Progress" else None,
                    now,
                ),
            )
            db.commit()
            return jsonify({
                "message": "Call record saved",
                "call_id": cursor.lastrowid,
                "source": source,
                "is_simulated": is_simulated,
            }), 201

        records = db.execute("SELECT * FROM calls ORDER BY id DESC").fetchall()
        return jsonify([dict(row) for row in records])
    finally:
        db.close()


@app.route("/api/calls/live")
def live_calls():
    """Return waiting and connected incoming calls strictly in FIFO arrival order."""
    db = get_db()
    try:
        waiting_rows = db.execute(
            """
            SELECT c.*,
                   COALESCE(NULLIF(NULLIF(TRIM(c.name), ''), 'Unknown Farmer'), f.name, 'Unknown Farmer') AS display_name
            FROM calls c
            LEFT JOIN farmers f ON f.phone = c.phone
            WHERE c.status IN ('Ringing', 'New', 'Unanswered')
            ORDER BY c.created_at ASC, c.id ASC
            """
        ).fetchall()

        connected_rows = db.execute(
            """
            SELECT c.*,
                   COALESCE(NULLIF(NULLIF(TRIM(c.name), ''), 'Unknown Farmer'), f.name, 'Unknown Farmer') AS display_name
            FROM calls c
            LEFT JOIN farmers f ON f.phone = c.phone
            WHERE c.status = 'In Progress'
            ORDER BY COALESCE(c.answered_at, c.created_at) ASC, c.id ASC
            """
        ).fetchall()

        recent_missed_rows = db.execute(
            """
            SELECT c.*,
                   COALESCE(NULLIF(NULLIF(TRIM(c.name), ''), 'Unknown Farmer'), f.name, 'Unknown Farmer') AS display_name
            FROM calls c
            LEFT JOIN farmers f ON f.phone = c.phone
            WHERE c.status IN ('Rejected', 'Missed', 'No Answer')
            ORDER BY COALESCE(c.ended_at, c.created_at) DESC, c.id DESC
            LIMIT 5
            """
        ).fetchall()

        waiting_list = [dict(r) for r in waiting_rows]
        connected_list = [dict(r) for r in connected_rows]
        recent_missed_list = [dict(r) for r in recent_missed_rows]

        return jsonify({
            "waiting_calls": waiting_list,
            "connected_calls": connected_list,
            "recent_missed_calls": recent_missed_list,
            "active_real_calls": [
                r for r in (waiting_list + connected_list)
                if (r.get("is_simulated") == 0 or r.get("source") == "twilio")
            ],
            "server_time": datetime.now().isoformat(timespec="seconds"),
        })
    finally:
        db.close()


@app.route("/api/calls/<int:call_id>", methods=["PATCH"])
def update_call(call_id):
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status", "")).strip()

    if not new_status:
        return jsonify({"error": "Missing status field"}), 400

    db = get_db()
    try:
        now = datetime.now().isoformat(timespec="seconds")
        fields = ["status = ?"]
        params = [new_status]

        if new_status == "In Progress":
            fields.append("answered_at = COALESCE(answered_at, ?)")
            params.append(now)

        if new_status in ("Completed", "Missed", "Rejected", "No Answer", "Failed", "Busy"):
            fields.append("ended_at = ?")
            params.append(now)

        if "duration_seconds" in data:
            try:
                fields.append("duration_seconds = ?")
                params.append(max(0, int(data["duration_seconds"])))
            except (TypeError, ValueError):
                pass

        if data.get("notes") is not None:
            fields.append("notes = ?")
            params.append(str(data["notes"]))

        params.append(call_id)
        cursor = db.execute(
            f"UPDATE calls SET {', '.join(fields)} WHERE id = ?",
            params,
        )
        db.commit()

        if cursor.rowcount == 0:
            return jsonify({"error": "Call not found"}), 404

        return jsonify({"message": "Call status updated", "call_id": call_id})
    finally:
        db.close()


# ------------------------------------------------------------------------------
# SMS Confirmation API (Preview, Send, History, Resend)
# ------------------------------------------------------------------------------

@app.route("/api/sms")
def list_sms():
    db = get_db()
    try:
        query = request.args.get("q", "").strip().lower()
        status_filter = request.args.get("status", "").strip().lower()

        rows = db.execute("SELECT * FROM sms_messages ORDER BY id DESC").fetchall()
        result = [dict(r) for r in rows]

        if query:
            result = [
                m for m in result
                if query in (m.get("farmer_name") or "").lower()
                or query in (m.get("phone") or "").lower()
                or query in (m.get("booking_code") or "").lower()
                or query in (m.get("message_text") or "").lower()
            ]
        if status_filter and status_filter != "all":
            result = [
                m for m in result
                if (m.get("delivery_status") or "").lower() == status_filter
            ]
        return jsonify(result)
    finally:
        db.close()


@app.route("/api/sms/preview", methods=["POST"])
def preview_sms():
    data = request.get_json(silent=True) or {}
    booking_id = data.get("booking_id")

    if not booking_id:
        return jsonify({"error": "booking_id is required"}), 400

    db = get_db()
    try:
        row = db.execute("SELECT * FROM bookings WHERE id = ?", (int(booking_id),)).fetchone()
        if not row:
            return jsonify({"error": "Booking not found"}), 404
        booking = _row_to_booking_dict(row)
        message_text, source_lang = build_hindi_booking_sms(booking)
        return jsonify({
            "booking_id": booking["id"],
            "booking_code": booking["booking_code"],
            "farmer_name": booking["name"],
            "phone": booking["phone"],
            "message_text": message_text,
            "source_language": source_lang,
            "target_language": "Hindi",
            "gateway_status": get_sms_config_status(),
        })
    finally:
        db.close()


@app.route("/api/sms/send", methods=["POST"])
def send_confirmation_sms():
    data = request.get_json(silent=True) or {}
    booking_id = data.get("booking_id")
    custom_message = str(data.get("message_text", "")).strip()

    db = get_db()
    try:
        booking = None
        if booking_id:
            row = db.execute("SELECT * FROM bookings WHERE id = ?", (int(booking_id),)).fetchone()
            if not row:
                return jsonify({"error": "Booking not found"}), 404
            booking = _row_to_booking_dict(row)

        if booking:
            phone = booking["phone"]
            farmer_name = booking["name"]
            booking_code = booking["booking_code"]
            generated_msg, source_lang = build_hindi_booking_sms(booking)
            message_text = custom_message or generated_msg
        else:
            phone = normalize_indian_phone(data.get("phone", ""))
            farmer_name = str(data.get("farmer_name", "")).strip()
            booking_code = str(data.get("booking_code", "")).strip()
            source_lang = str(data.get("source_language", "Malayalam")).strip() or "Malayalam"
            message_text = custom_message

        if not PHONE_RE.match(phone):
            return jsonify({"error": "Valid 10-digit farmer mobile number is required."}), 400
        if not message_text:
            return jsonify({"error": "SMS message text cannot be empty."}), 400

        callback_url = _absolute_callback_url("/webhooks/twilio/sms-status")
        dispatch = send_sms(phone, message_text, status_callback_url=callback_url)
        now = datetime.now().isoformat(timespec="seconds")
        sent_at = now if dispatch["delivery_status"] in ("queued", "sent", "delivered") else None

        cursor = db.execute(
            """
            INSERT INTO sms_messages (
                booking_id, booking_code, farmer_name, phone, message_text,
                source_language, target_language, provider, provider_sid,
                delivery_status, error_message, sent_at, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'Hindi', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                booking["id"] if booking else None,
                booking_code,
                farmer_name,
                phone,
                message_text,
                source_lang,
                dispatch["provider"],
                dispatch["provider_sid"],
                dispatch["delivery_status"],
                dispatch["error_message"],
                sent_at,
                now,
                now,
            ),
        )
        sms_id = cursor.lastrowid
        db.commit()

        saved_row = db.execute("SELECT * FROM sms_messages WHERE id = ?", (sms_id,)).fetchone()

        http_status = 200 if dispatch["delivery_status"] in ("queued", "sent", "delivered") else 400
        return jsonify({
            "sms": dict(saved_row),
            "delivery_status": dispatch["delivery_status"],
            "error": dispatch["error_message"] or None,
        }), http_status
    finally:
        db.close()


@app.route("/api/sms/<int:sms_id>/resend", methods=["POST"])
def resend_sms(sms_id):
    db = get_db()
    try:
        row = db.execute("SELECT * FROM sms_messages WHERE id = ?", (sms_id,)).fetchone()
        if not row:
            return jsonify({"error": "SMS record not found"}), 404

        callback_url = _absolute_callback_url("/webhooks/twilio/sms-status")
        dispatch = send_sms(row["phone"], row["message_text"], status_callback_url=callback_url)
        now = datetime.now().isoformat(timespec="seconds")
        sent_at = now if dispatch["delivery_status"] in ("queued", "sent", "delivered") else row["sent_at"]

        db.execute(
            """
            UPDATE sms_messages
            SET provider = ?,
                provider_sid = ?,
                delivery_status = ?,
                error_message = ?,
                sent_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                dispatch["provider"],
                dispatch["provider_sid"],
                dispatch["delivery_status"],
                dispatch["error_message"],
                sent_at,
                now,
                sms_id,
            ),
        )
        db.commit()

        updated_row = db.execute("SELECT * FROM sms_messages WHERE id = ?", (sms_id,)).fetchone()
        http_status = 200 if dispatch["delivery_status"] in ("queued", "sent", "delivered") else 400
        return jsonify({
            "sms": dict(updated_row),
            "delivery_status": dispatch["delivery_status"],
            "error": dispatch["error_message"] or None,
        }), http_status
    finally:
        db.close()


# ------------------------------------------------------------------------------
# Real Cloud Telephony Endpoints & Signed Twilio Webhooks
# ------------------------------------------------------------------------------

@app.route("/api/telephony/token")
def telephony_token():
    payload, error = generate_voice_access_token()
    if error:
        return jsonify({"error": error, "config": get_telephony_config_status()}), 400
    return jsonify(payload)


@app.route("/api/telephony/calls/<call_sid>/end", methods=["POST"])
def telephony_end_call(call_sid):
    ok, result = end_twilio_call(call_sid)
    if not ok:
        return jsonify({"error": result}), 400

    db = get_db()
    try:
        now = datetime.now().isoformat(timespec="seconds")
        db.execute(
            "UPDATE calls SET status = 'Completed', ended_at = ? WHERE call_sid = ?",
            (now, call_sid),
        )
        db.commit()
    finally:
        db.close()

    return jsonify({"message": "Call ended", "status": result})


@app.route("/webhooks/twilio/voice", methods=["POST"])
def twilio_voice_webhook():
    form_data = request.form.to_dict()
    signature = request.headers.get("X-Twilio-Signature", "")
    if not verify_twilio_signature(_public_request_url(), form_data, signature):
        return Response("Invalid Twilio signature", status=403)

    call_sid = form_data.get("CallSid", "").strip()
    from_number = form_data.get("From", "").strip()
    to_number = form_data.get("To", "").strip()
    normalized_phone = normalize_indian_phone(from_number) or from_number
    now = datetime.now().isoformat(timespec="seconds")

    db = get_db()
    try:
        farmer = db.execute(
            "SELECT name FROM farmers WHERE phone = ?", (normalized_phone,)
        ).fetchone()
        caller_name = farmer["name"] if farmer else "Unknown Farmer"

        existing = None
        if call_sid:
            existing = db.execute(
                "SELECT id FROM calls WHERE call_sid = ?", (call_sid,)
            ).fetchone()

        if not existing:
            db.execute(
                """
                INSERT INTO calls (
                    phone, name, status, call_sid, direction, to_number,
                    source, is_simulated, duration_seconds, created_at
                )
                VALUES (?, ?, 'Ringing', ?, 'inbound', ?, 'twilio', 0, 0, ?)
                """,
                (normalized_phone, caller_name, call_sid or None, to_number, now),
            )
            db.commit()
    finally:
        db.close()

    status_info = get_telephony_config_status()
    if not status_info["webhooks_ready"]:
        return Response(build_reject_twiml(), mimetype="text/xml")

    dial_status_url = _absolute_callback_url("/webhooks/twilio/dial-status")
    twiml = build_incoming_call_twiml(
        client_identity=status_info["client_identity"],
        dial_status_url=dial_status_url,
    )
    return Response(twiml, mimetype="text/xml")


@app.route("/webhooks/twilio/dial-status", methods=["POST"])
def twilio_dial_status_webhook():
    form_data = request.form.to_dict()
    signature = request.headers.get("X-Twilio-Signature", "")
    if not verify_twilio_signature(_public_request_url(), form_data, signature):
        return Response("Invalid Twilio signature", status=403)

    call_sid = form_data.get("CallSid", "").strip()
    dial_status = form_data.get("DialCallStatus", "").lower()
    duration = form_data.get("DialCallDuration") or form_data.get("CallDuration") or 0

    status_map = {
        "completed": "Completed",
        "answered": "Completed",
        "no-answer": "Missed",
        "busy": "Busy",
        "failed": "Failed",
        "canceled": "Missed",
    }
    mapped_status = status_map.get(dial_status, "Completed")

    if call_sid:
        db = get_db()
        try:
            now = datetime.now().isoformat(timespec="seconds")
            db.execute(
                """
                UPDATE calls
                SET status = ?,
                    duration_seconds = ?,
                    ended_at = ?
                WHERE call_sid = ?
                """,
                (mapped_status, int(duration or 0), now, call_sid),
            )
            db.commit()
        finally:
            db.close()

    return Response(
        '<?xml version="1.0" encoding="UTF-8"?><Response/>',
        mimetype="text/xml",
    )


@app.route("/webhooks/twilio/sms-status", methods=["POST"])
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
    mapped = status_map.get(raw_status, raw_status or "queued")

    if message_sid:
        db = get_db()
        try:
            now = datetime.now().isoformat(timespec="seconds")
            err_msg = f"Twilio error code: {error_code}" if error_code else ""
            db.execute(
                """
                UPDATE sms_messages
                SET delivery_status = ?,
                    error_message = CASE WHEN ? != '' THEN ? ELSE error_message END,
                    updated_at = ?
                WHERE provider_sid = ?
                """,
                (mapped, err_msg, err_msg, now, message_sid),
            )
            db.commit()
        finally:
            db.close()

    return ("", 204)


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "true").lower() == "true"
    app.run(debug=debug_mode)
