"""Booking engine: atomic availability checks for machines, tractors, and operators."""

import calendar
from datetime import date, datetime, timedelta
import math

from database import SERVICE_TYPES_BY_CODE, VILLAGES_BY_ID, get_schedule_config


WORK_START_HOUR = 6   # 06:00
WORK_END_HOUR = 20    # 20:00
SLOT_HOURS = list(range(WORK_START_HOUR, WORK_END_HOUR))  # 06:00..19:00 (14 hourly blocks)


def time_to_minutes(hhmm: str) -> int:
    parts = str(hhmm).strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format: {hhmm}")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"Out-of-range time: {hhmm}")
    return h * 60 + m


def minutes_to_time(total_min: int) -> str:
    h = min(23, max(0, total_min // 60))
    m = min(59, max(0, total_min % 60))
    return f"{h:02d}:{m:02d}"


def determine_season(iso_date: str) -> str:
    try:
        m = int(iso_date.split("-")[1])
    except (IndexError, ValueError):
        m = date.today().month
    if 6 <= m <= 10:
        return "Kharif (Soybean)"
    return "Rabi (Wheat)"


def estimate_duration_hours(service_row, quantity: float, requested_hours: float | None = None) -> float:
    unit = service_row["pricing_unit"]
    if unit == "hour":
        return max(0.5, float(quantity))
    if unit == "day":
        return float(WORK_END_HOUR - WORK_START_HOUR)
    # Acre-based (seed drill, combine harvester, straw reaper)
    if requested_hours and float(requested_hours) > 0:
        return max(0.5, round(float(requested_hours) * 2) / 2)
    raw = float(quantity) * float(service_row["default_hours_per_unit"])
    return max(1.0, math.ceil(raw * 2) / 2)


def compute_end_time(start_time: str, duration_hours: float) -> str:
    start_min = time_to_minutes(start_time)
    end_min = start_min + int(round(duration_hours * 60))
    return minutes_to_time(end_min)


def compute_end_date(booking_date: str, days: float) -> str:
    d_count = max(1, int(math.ceil(float(days))))
    start_dt = datetime.strptime(booking_date, "%Y-%m-%d").date()
    return (start_dt + timedelta(days=d_count - 1)).isoformat()


def intervals_overlap(s1: int, e1: int, s2: int, e2: int) -> bool:
    return s1 < e2 and e1 > s2


def _active_bookings_overlapping_date(conn, target_date: str, end_date: str | None = None, exclude_booking_id: int | None = None):
    ed = end_date or target_date
    params = [ed, target_date]
    sql = """
        SELECT b.*,
               m.unit_code AS machine_code, m.category AS machine_category,
               op.name AS operator_name,
               tr.unit_code AS coupled_tractor_code
        FROM bookings b
        JOIN machines m ON m.id = b.machine_id
        LEFT JOIN operators op ON op.id = b.operator_id
        LEFT JOIN machines tr ON tr.id = b.coupled_tractor_id
        WHERE b.status != 'cancelled'
          AND b.booking_date <= ?
          AND b.end_date >= ?
    """
    if exclude_booking_id is not None:
        sql += " AND b.id != ?"
        params.append(exclude_booking_id)
    rows = conn.execute(sql, params).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        svc = SERVICE_TYPES_BY_CODE.get(d["service_code"], {})
        d["service_name_en"] = svc.get("name_en", d["service_code"])
        d["billing_unit"] = svc.get("pricing_unit", "hour")
        d["village_name"] = VILLAGES_BY_ID.get(d["village_id"], {}).get("name", "")
        result.append(d)
    return result


def is_machine_free(bookings, machine_id: int, target_date: str, end_date: str, start_min: int, end_min: int) -> bool:
    for b in bookings:
        if b["machine_id"] != machine_id and b["coupled_tractor_id"] != machine_id:
            continue
        if b["billing_unit"] == "day" or end_date > target_date:
            # Multi-day or tool rental blocks full date range
            if b["booking_date"] <= end_date and b["end_date"] >= target_date:
                return False
        else:
            b_s = time_to_minutes(b["start_time"])
            b_e = time_to_minutes(b["end_time"])
            if intervals_overlap(start_min, end_min, b_s, b_e):
                return False
    return True


def is_operator_free(bookings, op_row, start_min: int, end_min: int) -> bool:
    shift_s = time_to_minutes(op_row["shift_start"])
    shift_e = time_to_minutes(op_row["shift_end"])
    if start_min < shift_s or end_min > shift_e:
        return False
    for b in bookings:
        if b["operator_id"] != op_row["id"]:
            continue
        b_s = time_to_minutes(b["start_time"])
        b_e = time_to_minutes(b["end_time"])
        if intervals_overlap(start_min, end_min, b_s, b_e):
            return False
    return True


def operator_has_skill(op_row, service_code: str) -> bool:
    skills = {s.strip().lower() for s in str(op_row["skills"]).split(",") if s.strip()}
    if service_code in skills:
        return True
    if service_code == "tractor_rotavator" and ("tractor" in skills or "rotavator" in skills):
        return True
    if service_code == "seed_drill" and ("seed_drill" in skills or "tractor" in skills):
        return True
    if service_code == "straw_reaper" and ("straw_reaper" in skills or "tractor" in skills):
        return True
    return False


def check_date_schedule(cfg: dict, target_date: str) -> tuple[bool, str]:
    """Return (is_open, reason) for a given YYYY-MM-DD date."""
    for bd in cfg.get("blocked_dates", []):
        if isinstance(bd, dict) and bd.get("date") == target_date:
            reason = bd.get("reason") or "Blocked by admin"
            return False, f"Bookings are closed on {target_date} ({reason})."
        if bd == target_date:
            return False, f"Bookings are closed on {target_date}."
    try:
        wd = str(datetime.strptime(target_date, "%Y-%m-%d").weekday())
        if not cfg.get("working_days", {}).get(wd, True):
            day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            return False, f"Business is closed on {day_names[int(wd)]}s. Please choose another working day."
    except ValueError:
        pass
    return True, ""


def get_machine_month_calendar(conn, machine_id: int, month_str: str) -> dict:
    """Return day-by-day availability for a machine (and its category) in YYYY-MM."""
    m = conn.execute("SELECT * FROM machines WHERE id = ?", (machine_id,)).fetchone()
    if not m:
        return {"error": "Machine not found."}
    m = dict(m)
    try:
        yr, mo = map(int, month_str.split("-"))
        _, num_days = calendar.monthrange(yr, mo)
    except Exception:
        today = date.today()
        yr, mo = today.year, today.month
        _, num_days = calendar.monthrange(yr, mo)
        month_str = f"{yr:04d}-{mo:02d}"

    cfg = get_schedule_config(conn)
    cat_units = conn.execute("SELECT id, status FROM machines WHERE category = ? AND status = 'active'", (m["category"],)).fetchall()
    first_day = f"{yr:04d}-{mo:02d}-01"
    last_day = f"{yr:04d}-{mo:02d}-{num_days:02d}"
    bookings = _active_bookings_overlapping_date(conn, first_day, last_day)
    wh = cfg.get("working_hours", {"start": "06:00", "end": "20:00"})
    wh_s, wh_e = time_to_minutes(wh.get("start", "06:00")), time_to_minutes(wh.get("end", "20:00"))

    days = []
    for d_num in range(1, num_days + 1):
        d_iso = f"{yr:04d}-{mo:02d}-{d_num:02d}"
        is_open, closed_reason = check_date_schedule(cfg, d_iso)
        if not is_open:
            days.append({"date": d_iso, "day": d_num, "available": False, "free_units": 0, "total_units": len(cat_units), "reason": closed_reason})
            continue
        if m["status"] != "active":
            days.append({"date": d_iso, "day": d_num, "available": False, "free_units": 0, "total_units": len(cat_units), "reason": "Under maintenance"})
            continue

        day_bookings = [b for b in bookings if b["booking_date"] <= d_iso <= b["end_date"]]
        free_units = 0
        for u in cat_units:
            u_busy = [b for b in day_bookings if b["machine_id"] == u["id"] or b["coupled_tractor_id"] == u["id"]]
            if not u_busy:
                free_units += 1
            elif all(b["billing_unit"] != "day" for b in u_busy):
                # Free if at least a 1-hour gap exists in working hours
                if any(is_machine_free(u_busy, u["id"], d_iso, d_iso, t, t + 60) for t in range(wh_s, wh_e, 60)):
                    free_units += 1

        this_busy = [b for b in day_bookings if b["machine_id"] == m["id"] or b["coupled_tractor_id"] == m["id"]]
        this_free = (not this_busy) or (
            all(b["billing_unit"] != "day" for b in this_busy)
            and any(is_machine_free(this_busy, m["id"], d_iso, d_iso, t, t + 60) for t in range(wh_s, wh_e, 60))
        )
        avail = this_free and free_units > 0
        reason = "Available" if avail else ("No machine available" if free_units == 0 else f"{m['unit_code']} is booked ({free_units} other unit(s) free)")
        days.append({"date": d_iso, "day": d_num, "available": avail, "free_units": free_units, "total_units": len(cat_units), "reason": reason})

    return {"month": month_str, "machine": m, "days": days}


def check_slot_options(
    conn,
    *,
    service_row,
    booking_date: str,
    start_time: str,
    quantity: float,
    requested_hours: float | None = None,
    preferred_machine_id: int | None = None,
    preferred_tool_category: str | None = None,
    preferred_operator_id: int | None = None,
    exclude_booking_id: int | None = None,
) -> dict:
    """Evaluate exact availability of machine, coupled tractor, and operator for a booking request."""
    cfg = get_schedule_config(conn)
    unit = service_row["pricing_unit"]
    service_code = service_row["code"]
    duration_hours = estimate_duration_hours(service_row, quantity, requested_hours)

    is_open, closed_reason = check_date_schedule(cfg, booking_date)
    if not is_open:
        return {
            "available": False,
            "reason": closed_reason,
            "end_date": booking_date,
            "start_time": start_time or "07:00",
            "end_time": start_time or "07:00",
            "duration_hours": duration_hours,
            "free_machines": [],
            "free_tractors": [],
            "free_operators": [],
            "pricing": {
                "billing_unit": unit,
                "quantity": float(quantity),
                "rate": float(service_row["rate"]),
                "subtotal": round(float(service_row["rate"]) * float(quantity), 2),
                "deposit_amount": float(service_row["deposit_amount"] or 0),
                "total_amount": round(float(service_row["rate"]) * float(quantity) + float(service_row["deposit_amount"] or 0), 2),
            },
        }

    wh = cfg.get("working_hours", {"start": "06:00", "end": "20:00"})
    wh_start_min = time_to_minutes(wh.get("start", "06:00"))
    wh_end_min = time_to_minutes(wh.get("end", "20:00"))

    if unit == "day":
        end_date = compute_end_date(booking_date, quantity)
        eff_start = wh.get("start", "06:00")
        eff_end = wh.get("end", "20:00")
    else:
        end_date = booking_date
        eff_start = start_time or "07:00"
        slots = cfg.get("time_slots", [])
        slot_entry = next((s for s in slots if s.get("time") == eff_start), None)
        if slots and slot_entry is not None and not slot_entry.get("enabled", True):
            return {
                "available": False,
                "reason": f"Time slot {eff_start} is disabled by admin. Please choose another time slot.",
                "end_date": end_date,
                "start_time": eff_start,
                "end_time": eff_start,
                "duration_hours": duration_hours,
                "free_machines": [],
                "free_tractors": [],
                "free_operators": [],
                "pricing": {
                    "billing_unit": unit,
                    "quantity": float(quantity),
                    "rate": float(service_row["rate"]),
                    "subtotal": round(float(service_row["rate"]) * float(quantity), 2),
                    "deposit_amount": 0.0,
                    "total_amount": round(float(service_row["rate"]) * float(quantity), 2),
                },
            }
        start_min_check = time_to_minutes(eff_start)
        end_min_check = start_min_check + int(round(duration_hours * 60))
        if start_min_check < wh_start_min or end_min_check > wh_end_min:
            return {
                "available": False,
                "reason": f"Bookings must fall within working hours ({wh.get('start', '06:00')} to {wh.get('end', '20:00')}).",
                "end_date": end_date,
                "start_time": eff_start,
                "end_time": minutes_to_time(min(end_min_check, 23 * 60 + 59)),
                "duration_hours": duration_hours,
                "free_machines": [],
                "free_tractors": [],
                "free_operators": [],
                "pricing": {
                    "billing_unit": unit,
                    "quantity": float(quantity),
                    "rate": float(service_row["rate"]),
                    "subtotal": round(float(service_row["rate"]) * float(quantity), 2),
                    "deposit_amount": 0.0,
                    "total_amount": round(float(service_row["rate"]) * float(quantity), 2),
                },
            }
        eff_end = minutes_to_time(end_min_check)

    start_min = time_to_minutes(eff_start)
    end_min = time_to_minutes(eff_end)
    overlapping = _active_bookings_overlapping_date(conn, booking_date, end_date, exclude_booking_id)

    # Determine allowed machine categories
    if service_code == "small_tools":
        if preferred_tool_category in ("battery_sprayer", "water_pump"):
            cats = (preferred_tool_category,)
        else:
            cats = ("battery_sprayer", "water_pump")
    elif service_code == "tractor_rotavator":
        cats = ("tractor",)
    else:
        cats = (service_row["primary_category"],)

    placeholders = ",".join("?" for _ in cats)
    cand_machines = conn.execute(
        f"SELECT * FROM machines WHERE status = 'active' AND category IN ({placeholders}) ORDER BY unit_code",
        cats,
    ).fetchall()
    free_machines = [
        dict(m) for m in cand_machines
        if is_machine_free(overlapping, m["id"], booking_date, end_date, start_min, end_min)
    ]

    # Coupled tractor check (Seed Drill & Straw Reaper are pulled by our tractor)
    free_tractors = []
    if service_row["requires_tractor"]:
        all_tractors = conn.execute(
            "SELECT * FROM machines WHERE status = 'active' AND category = 'tractor' ORDER BY unit_code"
        ).fetchall()
        free_tractors = [
            dict(t) for t in all_tractors
            if is_machine_free(overlapping, t["id"], booking_date, end_date, start_min, end_min)
        ]

    # Operator check
    free_operators = []
    if service_row["requires_operator"]:
        all_ops = conn.execute("SELECT * FROM operators WHERE status = 'active' ORDER BY code").fetchall()
        free_operators = [
            dict(op) for op in all_ops
            if operator_has_skill(op, service_code) and is_operator_free(overlapping, op, start_min, end_min)
        ]

    # Check preferred selections
    selected_machine = None
    selected_tractor = None
    selected_operator = None
    reason = ""

    if not free_machines:
        reason = f"All {service_row['name_en']} units are already booked during {eff_start}–{eff_end} on {booking_date}."
    elif preferred_machine_id is not None:
        selected_machine = next((m for m in free_machines if m["id"] == int(preferred_machine_id)), None)
        if not selected_machine:
            reason = f"The selected machine is already booked or in maintenance during {eff_start}–{eff_end} on {booking_date}. Please pick another free unit or time slot."
    else:
        selected_machine = free_machines[0]

    if not reason and service_row["requires_tractor"]:
        if not free_tractors:
            reason = f"No tractor is free to pull the {service_row['name_en']} during {eff_start}–{eff_end} on {booking_date}."
        else:
            selected_tractor = free_tractors[0]

    if not reason and service_row["requires_operator"]:
        if not free_operators:
            reason = f"All qualified operators are busy during {eff_start}–{eff_end} on {booking_date}. Please choose a different time slot."
        elif preferred_operator_id is not None:
            selected_operator = next((op for op in free_operators if op["id"] == int(preferred_operator_id)), None)
            if not selected_operator:
                reason = f"The selected operator is already assigned during {eff_start}–{eff_end}. Please choose another operator or time slot."
        else:
            # Prefer operator whose primary skill matches first
            def op_sort_key(op):
                skills = [s.strip().lower() for s in op["skills"].split(",")]
                primary_match = 0 if (skills and skills[0] == service_code) else 1
                busy_count = sum(1 for b in overlapping if b["operator_id"] == op["id"])
                return (primary_match, busy_count, op["code"])
            free_operators.sort(key=op_sort_key)
            selected_operator = free_operators[0]

    # Compute pricing preview using selected machine deposit if applicable
    rate = float(service_row["rate"])
    subtotal = round(rate * float(quantity), 2)
    deposit = 0.0
    if service_code == "small_tools":
        if selected_machine:
            deposit = float(selected_machine.get("deposit_amount") or service_row["deposit_amount"] or 500)
        else:
            deposit = float(service_row["deposit_amount"] or 500)
    total_amount = round(subtotal + deposit, 2)

    return {
        "available": reason == "",
        "reason": reason,
        "booking_date": booking_date,
        "end_date": end_date,
        "start_time": eff_start,
        "end_time": eff_end,
        "duration_hours": duration_hours,
        "free_machines": free_machines,
        "free_tractors": free_tractors,
        "free_operators": free_operators,
        "selected_machine": selected_machine,
        "selected_tractor": selected_tractor,
        "selected_operator": selected_operator,
        "pricing": {
            "billing_unit": unit,
            "quantity": float(quantity),
            "rate": rate,
            "subtotal": subtotal,
            "deposit_amount": deposit,
            "total_amount": total_amount,
        },
    }


def generate_booking_code(conn, booking_date: str) -> str:
    ymd = booking_date.replace("-", "")[2:]  # YYMMDD
    row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM bookings WHERE booking_code LIKE ?",
        (f"DA-{ymd}-%",),
    ).fetchone()
    seq = (row["cnt"] or 0) + 1
    code = f"DA-{ymd}-{seq:03d}"
    while conn.execute("SELECT 1 FROM bookings WHERE booking_code = ?", (code,)).fetchone():
        seq += 1
        code = f"DA-{ymd}-{seq:03d}"
    return code
