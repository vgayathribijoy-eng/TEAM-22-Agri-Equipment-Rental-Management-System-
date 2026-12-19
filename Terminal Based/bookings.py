"""Equipment rental booking, history viewing, and return management."""

from datetime import datetime, timedelta

from database import get_connection
from equipment import display_equipment_table, list_equipment
from notifications import send_booking_notifications, send_return_notifications


def prompt_booking_date():
    """Prompt for a valid booking start date (today or future, YYYY-MM-DD)."""
    today = datetime.now().date()
    while True:
        raw = input(f"Enter Booking Date (YYYY-MM-DD, default {today}): ").strip()
        if raw == "":
            return today
        try:
            chosen_date = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            print("  [!] Invalid date format. Please use YYYY-MM-DD (e.g., 2026-12-20).")
            continue

        if chosen_date < today:
            print(f"  [!] Booking date cannot be in the past (earliest: {today}).")
            continue
        return chosen_date


def prompt_duration():
    """Prompt for rental duration in days (1 to 30)."""
    while True:
        raw = input("Enter Duration in days (1-30): ").strip()
        if not raw.isdigit():
            print("  [!] Please enter a valid positive whole number.")
            continue
        days = int(raw)
        if 1 <= days <= 30:
            return days
        print("  [!] Duration must be between 1 and 30 days.")


def rent_equipment(user):
    """Allow the logged-in user to rent an available piece of equipment."""
    available = list_equipment(only_available=True)
    if not available:
        print("\n[!] Sorry, all equipment is currently rented out.")
        return

    display_equipment_table(available, "Available Equipment for Rent")

    raw_id = input("\nEnter Equipment ID to rent (or press Enter to cancel): ").strip()
    if raw_id == "":
        print("  Booking cancelled.")
        return
    if not raw_id.isdigit():
        print("  [!] Invalid Equipment ID.")
        return

    equipment_id = int(raw_id)
    selected = next((item for item in available if item["id"] == equipment_id), None)
    if selected is None:
        print("  [!] That equipment ID is invalid or currently unavailable.")
        return

    start_date = prompt_booking_date()
    duration_days = prompt_duration()
    end_date = start_date + timedelta(days=duration_days - 1)
    total_cost = selected["daily_rate"] * duration_days

    start_str = start_date.strftime("%Y-%m-%d")
    end_str = end_date.strftime("%Y-%m-%d")

    print("\n--- Confirm Booking ---")
    print(f"  Equipment    : {selected['name']} ({selected['category']})")
    print(f"  Description  : {selected['description']}")
    print(f"  Booking Date : {start_str}")
    print(f"  End Date     : {end_str}")
    print(f"  Duration     : {duration_days} day(s)")
    print(f"  Daily Rate   : Rs. {selected['daily_rate']:.2f}")
    print(f"  Total Cost   : Rs. {total_cost:.2f}")

    confirm = input("\nConfirm booking? (y/n): ").strip().lower()
    if confirm not in ("y", "yes"):
        print("  Booking cancelled.")
        return

    conn = get_connection()
    booking = None
    try:
        # Acquire a write lock immediately to prevent double-booking race conditions
        conn.execute("BEGIN IMMEDIATE")

        equip_row = conn.execute(
            "SELECT * FROM equipment WHERE id = ?",
            (equipment_id,),
        ).fetchone()

        if equip_row is None or equip_row["is_available"] != 1:
            conn.rollback()
            print("\n[!] Sorry, this equipment is no longer available (already booked).")
            return

        overlap = conn.execute(
            """
            SELECT id FROM bookings
            WHERE equipment_id = ?
              AND status = 'Active'
              AND booking_date <= ?
              AND end_date >= ?
            """,
            (equipment_id, end_str, start_str),
        ).fetchone()

        if overlap is not None:
            conn.rollback()
            print("\n[!] Double booking prevented: overlapping active booking exists.")
            return

        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor = conn.execute(
            """
            INSERT INTO bookings (
                user_id, equipment_id, booking_date, end_date,
                duration_days, total_cost, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'Active', ?)
            """,
            (
                user["id"],
                equipment_id,
                start_str,
                end_str,
                duration_days,
                total_cost,
                created_at,
            ),
        )
        booking_id = cursor.lastrowid

        conn.execute(
            "UPDATE equipment SET is_available = 0 WHERE id = ?",
            (equipment_id,),
        )
        conn.commit()

        booking = {
            "id": booking_id,
            "user_id": user["id"],
            "equipment_id": equipment_id,
            "booking_date": start_str,
            "end_date": end_str,
            "duration_days": duration_days,
            "total_cost": total_cost,
            "status": "Active",
            "created_at": created_at,
        }
    except Exception as exc:
        conn.rollback()
        print(f"\n[!] Failed to create booking: {exc}")
        return
    finally:
        conn.close()

    print(f"\n[✓] Booking #{booking['id']} confirmed for {selected['name']}!")
    send_booking_notifications(user, booking, selected)


def get_user_bookings(user_id):
    """Fetch all bookings for a user along with equipment details."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                b.id,
                b.equipment_id,
                e.name AS equipment_name,
                e.category AS equipment_category,
                b.booking_date,
                b.end_date,
                b.duration_days,
                b.total_cost,
                b.status,
                b.created_at,
                b.returned_at
            FROM bookings b
            JOIN equipment e ON b.equipment_id = e.id
            WHERE b.user_id = ?
            ORDER BY
                CASE WHEN b.status = 'Active' THEN 0 ELSE 1 END,
                b.id DESC
            """,
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _print_bookings_table(bookings, title="My Rentals"):
    """Display a list of bookings in a formatted table."""
    print(f"\n--- {title} ---")
    if not bookings:
        print("  You have no bookings yet.")
        return

    header = (
        f"{'Booking ID':<11} {'Equipment':<24} {'Start Date':<12} "
        f"{'Days':<5} {'Cost':<12} {'Status':<10}"
    )
    print(header)
    print("-" * len(header))
    for b in bookings:
        cost_str = f"Rs. {b['total_cost']:.2f}"
        print(
            f"#{b['id']:<10} {b['equipment_name']:<24} {b['booking_date']:<12} "
            f"{b['duration_days']:<5} {cost_str:<12} {b['status']:<10}"
        )


def return_equipment(user):
    """Allow the user to return one of their active rentals."""
    bookings = get_user_bookings(user["id"])
    active = [b for b in bookings if b["status"] == "Active"]

    if not active:
        print("\n[!] You have no active rentals to return.")
        return

    _print_bookings_table(active, "Active Rentals")
    raw_id = input("\nEnter Booking ID to return (or press Enter to cancel): ").strip().lstrip("#")
    if raw_id == "":
        print("  Return cancelled.")
        return
    if not raw_id.isdigit():
        print("  [!] Invalid Booking ID.")
        return

    booking_id = int(raw_id)
    target = next((b for b in active if b["id"] == booking_id), None)
    if target is None:
        print("  [!] No active booking found with that ID under your account.")
        return

    confirm = (
        input(f"Return {target['equipment_name']} (Booking #{booking_id})? (y/n): ")
        .strip()
        .lower()
    )
    if confirm not in ("y", "yes"):
        print("  Return cancelled.")
        return

    returned_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT id, equipment_id, status FROM bookings
            WHERE id = ? AND user_id = ?
            """,
            (booking_id, user["id"]),
        ).fetchone()

        if row is None or row["status"] != "Active":
            conn.rollback()
            print("\n[!] This booking is already returned or unavailable.")
            return

        conn.execute(
            """
            UPDATE bookings
            SET status = 'Returned', returned_at = ?
            WHERE id = ?
            """,
            (returned_at, booking_id),
        )
        conn.execute(
            "UPDATE equipment SET is_available = 1 WHERE id = ?",
            (row["equipment_id"],),
        )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        print(f"\n[!] Failed to return equipment: {exc}")
        return
    finally:
        conn.close()

    target["status"] = "Returned"
    target["returned_at"] = returned_at
    equipment_item = {
        "name": target["equipment_name"],
        "category": target["equipment_category"],
    }

    print(
        f"\n[✓] {target['equipment_name']} returned successfully! "
        f"It is now available for rent again."
    )
    send_return_notifications(user, target, equipment_item)


def view_my_rentals(user):
    """Show current and previous bookings and offer equipment return option."""
    while True:
        bookings = get_user_bookings(user["id"])
        _print_bookings_table(bookings, "My Rentals (Current & Previous)")

        active_exists = any(b["status"] == "Active" for b in bookings)
        if not active_exists:
            break

        print("\n  1. Return Equipment")
        print("  2. Back to Main Menu")
        choice = input("Choose an option (1-2): ").strip()
        if choice == "1":
            return_equipment(user)
        elif choice == "2":
            break
        else:
            print("  [!] Invalid option. Please enter 1 or 2.")
