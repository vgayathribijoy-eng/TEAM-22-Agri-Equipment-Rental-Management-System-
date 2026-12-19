"""Equipment listing, filtering, and lookup functions."""

from database import get_connection


def get_categories():
    """Return equipment categories with total and available counts."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                category,
                COUNT(*) AS total,
                SUM(CASE WHEN is_available = 1 THEN 1 ELSE 0 END) AS available,
                MIN(daily_rate) AS daily_rate
            FROM equipment
            GROUP BY category
            ORDER BY MIN(id)
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def list_equipment(only_available=False, category=None):
    """Fetch equipment rows filtered by availability and/or category."""
    query = "SELECT * FROM equipment WHERE 1 = 1"
    params = []

    if only_available:
        query += " AND is_available = 1"
    if category:
        query += " AND category = ?"
        params.append(category)

    query += " ORDER BY id"

    conn = get_connection()
    try:
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_equipment_by_id(equipment_id):
    """Fetch a single equipment item by ID."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM equipment WHERE id = ?",
            (equipment_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def display_equipment_table(items, title="Equipment List"):
    """Print equipment records in a readable terminal table."""
    print(f"\n--- {title} ---")
    if not items:
        print("  No equipment found matching your selection.")
        return

    header = f"{'ID':<4} {'Name':<24} {'Category':<20} {'Rate/Day':<12} {'Status':<10}"
    print(header)
    print("-" * len(header))
    for item in items:
        status = "Available" if item["is_available"] == 1 else "Rented"
        rate_str = f"Rs. {item['daily_rate']:.2f}"
        print(
            f"{item['id']:<4} {item['name']:<24} {item['category']:<20} "
            f"{rate_str:<12} {status:<10}"
        )


def browse_equipment():
    """Interactive menu to browse all, available, or category-filtered equipment."""
    while True:
        print("\n--- Browse Equipment ---")
        categories = get_categories()
        print("  Summary:")
        for cat in categories:
            print(
                f"    - {cat['category']:<18}: {cat['available']}/{cat['total']} available "
                f"(Rs. {cat['daily_rate']:.2f}/day)"
            )

        print("\n  1. View All Equipment")
        print("  2. View Available Equipment Only")
        print("  3. Filter by Category")
        print("  4. Back to Main Menu")

        choice = input("Choose an option (1-4): ").strip()
        if choice == "1":
            display_equipment_table(list_equipment(), "All Equipment")
        elif choice == "2":
            display_equipment_table(
                list_equipment(only_available=True), "Available Equipment"
            )
        elif choice == "3":
            print("\nSelect a category:")
            for index, cat in enumerate(categories, start=1):
                print(
                    f"  {index}. {cat['category']} "
                    f"({cat['available']}/{cat['total']} available)"
                )
            cat_choice = input(f"Enter category number (1-{len(categories)}): ").strip()
            if cat_choice.isdigit() and 1 <= int(cat_choice) <= len(categories):
                selected = categories[int(cat_choice) - 1]["category"]
                display_equipment_table(
                    list_equipment(category=selected), f"{selected} List"
                )
            else:
                print("  [!] Invalid category choice.")
        elif choice == "4":
            break
        else:
            print("  [!] Invalid option. Please enter a number from 1 to 4.")
