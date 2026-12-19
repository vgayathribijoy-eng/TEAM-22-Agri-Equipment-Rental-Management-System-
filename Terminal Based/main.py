"""Main terminal menu for the Agricultural Equipment Rental System."""

from auth import login_user, register_user, view_profile
from bookings import rent_equipment, view_my_rentals
from database import init_db
from equipment import browse_equipment

def print_banner():
    """Display the application title banner."""
    print("=" * 56)
    print("      AGRICULTURAL EQUIPMENT RENTAL SYSTEM")
    print("=" * 56)


def main_menu(user):
    """Display the logged-in user's main menu."""
    while True:
        print(f"\n--- Main Menu (Logged in as: {user['name']}) ---")
        print("  1. Browse Equipment")
        print("  2. Rent Equipment")
        print("  3. My Rentals")
        print("  4. My Profile")
        print("  5. Logout")

        choice = input("Choose an option (1-5): ").strip()
        if choice == "1":
            browse_equipment()
        elif choice == "2":
            rent_equipment(user)
        elif choice == "3":
            view_my_rentals(user)
        elif choice == "4":
            view_profile(user)
        elif choice == "5":
            print(f"\n[✓] Logged out successfully. Goodbye, {user['name']}!")
            break
        else:
            print("  [!] Invalid option. Please enter a number from 1 to 5.")


def run():
    """Initialize the database and start the interactive menu loop."""
    init_db()
    print_banner()

    while True:
        print("\n--- Welcome Menu ---")
        print("  1. Register")
        print("  2. Login")
        print("  3. Exit")

        choice = input("Choose an option (1-3): ").strip()
        if choice == "1":
            register_user()
        elif choice == "2":
            user = login_user()
            if user is not None:
                main_menu(user)
        elif choice == "3":
            print("\nThank you for using the Agricultural Equipment Rental System!")
            break
        else:
            print("  [!] Invalid option. Please enter a number from 1 to 3.")


if __name__ == "__main__":
    try:
        run()
    except (KeyboardInterrupt, EOFError):
        print("\n\nExiting application. Goodbye!")
