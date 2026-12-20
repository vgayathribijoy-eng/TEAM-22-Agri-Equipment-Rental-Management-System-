"""Booking engine: atomic availability checks for machines, tractors, and operators."""

from datetime import date, datetime, timedelta
import math
import uuid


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
        SELECT b.*, st.code AS service_code, st.name_en AS service_name_en,
               m.unit_code AS machine_code, m.category AS machine_category,
               v.name AS village_name, op.name AS operator_name,
               tr.unit_code AS coupled_tractor_code
        FROM bookings b
        JOIN service_types st ON st.id = b.service_type_id
        JOIN machines m ON m.id = b.machine_id
        JOIN villages v ON v.id = b.village_id
        LEFT JOIN operators op ON op.id = b.operator_id
        LEFT JOIN machines tr ON tr.id = b.coupled_tractor_id
        WHERE b.status != 'cancelled'
          AND b.booking_date <= ?
          AND b.end_date >= ?
    """
    if exclude_booking_id is not None:
        sql += " AND b.id != ?"
        params.append(exclude_booking_id)
    return conn.execute(sql, params).fetchall()


def _blocked_slots_overlapping_date(conn, target_date: str, end_date: str | None = None):
    ed = end_date or target_date
    return conn.execute(
        """
        SELECT * FROM blocked_slots
        WHERE block_date >= ? AND block_date <= ?
        """,
        (target_date, ed),
    ).fetchall()


def is_machine_free(bookings, machine_id: int, target_date: str, end_date: str, start_min: int, end_min: int, blocked_slots=None) -> bool:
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
    if blocked_slots:
        for bs in blocked_slots:
            if bs["machine_id"] is not None and bs["machine_id"] != machine_id:
                continue
            if bs["block_date"] < target_date or bs["block_date"] > end_date:
                continue
            s_min = time_to_minutes(bs["start_time"])
            e_min = time_to_minutes(bs["end_time"])
            if intervals_overlap(start_min, end_min, s_min, e_min):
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


def check_slot_options(
    conn,
    *,
    service_row,
    booking_date: str,
    start_time: str,
    quantity: float,
    days: float | None = None,
    hours: float | None = None,
    requested_hours: float | None = None,
    preferred_machine_id: int | None = None,
    preferred_tool_category: str | None = None,
    preferred_operator_id: int | None = None,
    exclude_booking_id: int | None = None,
) -> dict:
    """Evaluate exact availability of machine, coupled tractor, and operator for a booking request."""
    unit = service_row["pricing_unit"]
    service_code = service_row["code"]

    num_days = float(days) if days is not None else (float(quantity) if unit == "day" else 1.0)
    num_hours = float(hours) if hours is not None else (float(quantity) if unit == "hour" else 0.0)

    if unit == "day":
        num_days = max(0.0, num_days)
        num_hours = max(0.0, num_hours)
        effective_qty = round(num_days + (num_hours / 24.0), 2)
        if effective_qty <= 0:
            effective_qty = max(0.25, float(quantity))
        span_days = max(1, int(math.ceil(effective_qty)))
        end_date = compute_end_date(booking_date, span_days)
        duration_hours = round(num_days * (WORK_END_HOUR - WORK_START_HOUR) + num_hours, 2) or float(WORK_END_HOUR - WORK_START_HOUR)
        eff_start = "06:00"
        eff_end = "20:00"
    elif unit == "hour":
        num_days = max(1.0, num_days)
        num_hours = max(0.5, num_hours if num_hours > 0 else float(quantity))
        effective_qty = round(num_days * num_hours, 2)
        duration_hours = num_hours
        end_date = compute_end_date(booking_date, int(math.ceil(num_days)))
        eff_start = start_time or "07:00"
        start_min_check = time_to_minutes(eff_start)
        end_min_check = start_min_check + int(round(duration_hours * 60))
        if start_min_check < WORK_START_HOUR * 60 or end_min_check > WORK_END_HOUR * 60:
            rate = float(service_row["rate"])
            subtotal = round(rate * effective_qty, 2)
            deposit = float(service_row["deposit_amount"] or 0)
            return {
                "available": False,
                "reason": f"Daily hours ({eff_start} + {duration_hours}h) must fall within operating hours ({WORK_START_HOUR:02d}:00 to {WORK_END_HOUR:02d}:00).",
                "end_date": end_date,
                "start_time": eff_start,
                "end_time": minutes_to_time(min(end_min_check, 23 * 60 + 59)),
                "duration_hours": duration_hours,
                "days": num_days,
                "hours": num_hours,
                "free_machines": [],
                "free_tractors": [],
                "free_operators": [],
                "pricing": {
                    "billing_unit": unit,
                    "quantity": effective_qty,
                    "days": num_days,
                    "hours": num_hours,
                    "rate": rate,
                    "subtotal": subtotal,
                    "deposit_amount": deposit,
                    "total_amount": round(subtotal + deposit, 2),
                },
            }
        eff_end = minutes_to_time(end_min_check)
    else:
        # Acre-based
        num_days = max(1.0, num_days)
        effective_qty = float(quantity)
        if num_hours > 0:
            duration_hours = num_hours
        else:
            duration_hours = estimate_duration_hours(service_row, effective_qty, requested_hours)
            num_hours = duration_hours
        end_date = compute_end_date(booking_date, int(math.ceil(num_days)))
        eff_start = start_time or "07:00"
        start_min_check = time_to_minutes(eff_start)
        end_min_check = start_min_check + int(round(duration_hours * 60))
        if start_min_check < WORK_START_HOUR * 60 or end_min_check > WORK_END_HOUR * 60:
            rate = float(service_row["rate"])
            subtotal = round(rate * effective_qty, 2)
            deposit = float(service_row["deposit_amount"] or 0)
            return {
                "available": False,
                "reason": f"Bookings must fall within operating hours ({WORK_START_HOUR:02d}:00 to {WORK_END_HOUR:02d}:00).",
                "end_date": end_date,
                "start_time": eff_start,
                "end_time": minutes_to_time(min(end_min_check, 23 * 60 + 59)),
                "duration_hours": duration_hours,
                "days": num_days,
                "hours": num_hours,
                "free_machines": [],
                "free_tractors": [],
                "free_operators": [],
                "pricing": {
                    "billing_unit": unit,
                    "quantity": effective_qty,
                    "days": num_days,
                    "hours": num_hours,
                    "rate": rate,
                    "subtotal": subtotal,
                    "deposit_amount": deposit,
                    "total_amount": round(subtotal + deposit, 2),
                },
            }
        eff_end = minutes_to_time(end_min_check)

    start_min = time_to_minutes(eff_start)
    end_min = time_to_minutes(eff_end)
    overlapping = _active_bookings_overlapping_date(conn, booking_date, end_date, exclude_booking_id)
    blocked_slots = _blocked_slots_overlapping_date(conn, booking_date, end_date)

    # Check if requested slot is outside all enabled time_slots when time_slots exist
    if unit != "day":
        enabled_slots = conn.execute(
            "SELECT * FROM time_slots WHERE is_enabled = 1 ORDER BY start_time"
        ).fetchall()
        if enabled_slots:
            # Allow if start_time matches any enabled slot OR falls within overall enabled range
            min_s = min(time_to_minutes(s["start_time"]) for s in enabled_slots)
            max_e = max(time_to_minutes(s["end_time"]) for s in enabled_slots)
            if start_min < min_s or end_min > max_e:
                return {
                    "available": False,
                    "reason": f"Selected time ({eff_start}–{eff_end}) is outside Admin-enabled booking hours ({minutes_to_time(min_s)}–{minutes_to_time(max_e)}).",
                    "end_date": end_date,
                    "start_time": eff_start,
                    "end_time": eff_end,
                    "duration_hours": duration_hours,
                    "free_machines": [],
                    "free_tractors": [],
                    "free_operators": [],
                }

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
        if is_machine_free(overlapping, m["id"], booking_date, end_date, start_min, end_min, blocked_slots)
    ]

    # Coupled tractor check (Seed Drill & Straw Reaper are pulled by our tractor)
    free_tractors = []
    if service_row["requires_tractor"]:
        all_tractors = conn.execute(
            "SELECT * FROM machines WHERE status = 'active' AND category = 'tractor' ORDER BY unit_code"
        ).fetchall()
        free_tractors = [
            dict(t) for t in all_tractors
            if is_machine_free(overlapping, t["id"], booking_date, end_date, start_min, end_min, blocked_slots)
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
            assigned_op_id = selected_machine.get("assigned_operator_id") if selected_machine else None
            if assigned_op_id:
                selected_operator = next((op for op in free_operators if op["id"] == int(assigned_op_id)), None)
            if not selected_operator:
                # Prefer operator whose primary skill matches first
                def op_sort_key(op):
                    skills = [s.strip().lower() for s in op["skills"].split(",")]
                    primary_match = 0 if (skills and skills[0] == service_code) else 1
                    busy_count = sum(1 for b in overlapping if b["operator_id"] == op["id"])
                    return (primary_match, busy_count, op["code"])
                free_operators.sort(key=op_sort_key)
                selected_operator = free_operators[0]

    # Compute pricing preview using machine rental_price override if configured
    custom_price = float(selected_machine.get("rental_price") or 0) if selected_machine else 0.0
    rate = custom_price if custom_price > 0 else float(service_row["rate"])
    subtotal = round(rate * float(effective_qty), 2)
    deposit = 0.0
    if selected_machine and float(selected_machine.get("deposit_amount") or 0) > 0:
        deposit = float(selected_machine["deposit_amount"])
    elif float(service_row["deposit_amount"] or 0) > 0:
        deposit = float(service_row["deposit_amount"])
    elif service_code == "small_tools":
        deposit = 500.0
    total_amount = round(subtotal + deposit, 2)

    return {
        "available": reason == "",
        "reason": reason,
        "booking_date": booking_date,
        "end_date": end_date,
        "start_time": eff_start,
        "end_time": eff_end,
        "duration_hours": duration_hours,
        "days": num_days,
        "hours": num_hours,
        "free_machines": free_machines,
        "free_tractors": free_tractors,
        "free_operators": free_operators,
        "selected_machine": selected_machine,
        "selected_tractor": selected_tractor,
        "selected_operator": selected_operator,
        "pricing": {
            "billing_unit": unit,
            "quantity": float(effective_qty),
            "days": num_days,
            "hours": num_hours,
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


_SERVICE_CATEGORY_FILTER = {
    "tractor_rotavator": ("tractor",),
    "seed_drill": ("seed_drill", "tractor"),
    "combine_harvester": ("combine_harvester",),
    "straw_reaper": ("straw_reaper", "tractor"),
    "small_tools": ("battery_sprayer", "water_pump"),
}


def get_day_availability_board(conn, target_date: str, service_code: str | None = None) -> dict:
    """Compute hourly machine and operator availability for a single date from bookings."""
    overlapping = _active_bookings_overlapping_date(conn, target_date, target_date)

    machines_rows = conn.execute(
        "SELECT id, unit_code, name, category, brand_model, deposit_amount, status "
        "FROM machines WHERE status != 'retired' ORDER BY category, unit_code"
    ).fetchall()
    operators_rows = conn.execute(
        "SELECT id, code, name, skills, shift_start, shift_end, status "
        "FROM operators WHERE status != 'inactive' ORDER BY code"
    ).fetchall()

    if service_code and service_code in _SERVICE_CATEGORY_FILTER:
        allowed_cats = _SERVICE_CATEGORY_FILTER[service_code]
        machines_rows = [m for m in machines_rows if m["category"] in allowed_cats]

    machines_out = []
    for m in machines_rows:
        m_id = m["id"]
        is_maint = m["status"] == "maintenance"

        # Find all active bookings that block this machine (directly or as coupled tractor)
        m_bookings = [
            b for b in overlapping
            if b["machine_id"] == m_id or b["coupled_tractor_id"] == m_id
        ]
        booked_slots = [
            {
                "booking_code": b["booking_code"],
                "service_code": b["service_code"],
                "start_time": b["start_time"],
                "end_time": b["end_time"],
                "booking_date": b["booking_date"],
                "end_date": b["end_date"],
                "billing_unit": b["billing_unit"],
                "village_name": b["village_name"],
                "is_coupled_tractor": b["coupled_tractor_id"] == m_id,
                "pulled_unit": b["machine_code"] if b["coupled_tractor_id"] == m_id else None,
            }
            for b in m_bookings
        ]

        hours_out = []
        for h in SLOT_HOURS:
            t_str = f"{h:02d}:00"
            if is_maint:
                hours_out.append({
                    "hour": h,
                    "time": t_str,
                    "state": "maintenance",
                    "label": "Under Maintenance",
                })
                continue

            h_s = h * 60
            h_e = (h + 1) * 60
            blocking = None
            for b in m_bookings:
                is_multi_or_day = (
                    b["end_date"] > target_date
                    or b["booking_date"] < target_date
                    or b["billing_unit"] == "day"
                )
                if is_multi_or_day:
                    blocking = b
                    break
                b_s = time_to_minutes(b["start_time"])
                b_e = time_to_minutes(b["end_time"])
                if intervals_overlap(h_s, h_e, b_s, b_e):
                    blocking = b
                    break

            if blocking is not None:
                if blocking["coupled_tractor_id"] == m_id:
                    label = f"Busy: Pulling {blocking['machine_code']} ({blocking['start_time']}–{blocking['end_time']}, {blocking['village_name']})"
                elif blocking["billing_unit"] == "day" or blocking["end_date"] > target_date or blocking["booking_date"] < target_date:
                    label = f"Booked all day ({blocking['booking_date']} to {blocking['end_date']}, {blocking['village_name']})"
                else:
                    label = f"Booked {blocking['start_time']}–{blocking['end_time']} ({blocking['village_name']})"
                hours_out.append({
                    "hour": h,
                    "time": t_str,
                    "state": "booked",
                    "label": label,
                })
            else:
                hours_out.append({
                    "hour": h,
                    "time": t_str,
                    "state": "free",
                    "label": "Free",
                })

        machines_out.append({
            "id": m["id"],
            "unit_code": m["unit_code"],
            "name": m["name"],
            "category": m["category"],
            "brand_model": m["brand_model"],
            "deposit_amount": float(m["deposit_amount"] or 0),
            "status": m["status"],
            "booked_slots": booked_slots,
            "hours": hours_out,
        })

    active_ops = [op for op in operators_rows if op["status"] == "active"]
    total_active_ops = len(active_ops)
    operators_summary = []
    for h in SLOT_HOURS:
        h_s = h * 60
        h_e = (h + 1) * 60
        free_count = 0
        busy_codes = []
        for op in active_ops:
            if is_operator_free(overlapping, op, h_s, h_e):
                free_count += 1
            else:
                busy_codes.append(op["code"])
        operators_summary.append({
            "hour": h,
            "time": f"{h:02d}:00",
            "free": free_count,
            "total": total_active_ops,
            "busy_codes": busy_codes,
        })

    return {
        "date": target_date,
        "work_start_hour": WORK_START_HOUR,
        "work_end_hour": WORK_END_HOUR,
        "hours": [f"{h:02d}:00" for h in SLOT_HOURS],
        "machines": machines_out,
        "operators_summary": operators_summary,
        "total_active_operators": total_active_ops,
    }
