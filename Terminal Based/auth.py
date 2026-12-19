"""Authentication, password hashing, and user profile management."""

import getpass
import hashlib
import hmac
import re
import secrets
import sqlite3
import sys
from datetime import datetime

from database import get_connection

HASH_ITERATIONS = 100_000


def hash_password(password, salt=None):
    """Hash a password with PBKDF2-HMAC-SHA256 and a random salt."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        HASH_ITERATIONS,
    )
    return digest.hex(), salt


def verify_password(password, stored_hash, salt):
    """Safely verify a plain-text password against the stored hash and salt."""
    computed_hash, _ = hash_password(password, salt)
    return hmac.compare_digest(computed_hash, stored_hash)


def normalize_mobile(mobile):
    """Strip spaces and hyphens from a mobile number."""
    return re.sub(r"[\s\-]", "", mobile.strip())


def is_valid_mobile(mobile):
    """Validate a 10-digit mobile number."""
    return bool(re.fullmatch(r"\d{10}", mobile))


def is_valid_email(email):
    """Validate basic email address format."""
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()))


def prompt_non_empty(label):
    """Prompt until a non-empty string is entered."""
    while True:
        value = input(label).strip()
        if value:
            return value
        print("  [!] This field cannot be empty. Please try again.")


def prompt_password(label):
    """Prompt for a password using hidden input when in an interactive terminal."""
    if not sys.stdin.isatty():
        return input(label)
    try:
        return getpass.getpass(label)
    except (EOFError, OSError):
        return input(label)


def register_user():
    """Register a new farmer/user account in SQLite."""
    print("\n--- Register New Account ---")

    while True:
        name = prompt_non_empty("Full Name: ")
        if len(name) >= 2:
            break
        print("  [!] Name must be at least 2 characters long.")

    while True:
        raw_mobile = input("Mobile Number (10 digits): ")
        mobile = normalize_mobile(raw_mobile)
        if is_valid_mobile(mobile):
            break
        print("  [!] Please enter a valid 10-digit mobile number.")

    while True:
        email = input("Email Address: ").strip()
        if is_valid_email(email):
            break
        print("  [!] Please enter a valid email address (e.g., farmer@example.com).")

    address = prompt_non_empty("Address (Village / City / District): ")

    while True:
        password = prompt_password("Password (min 6 characters): ")
        if len(password) < 6:
            print("  [!] Password must be at least 6 characters long.")
            continue
        confirm = prompt_password("Confirm Password: ")
        if password != confirm:
            print("  [!] Passwords do not match. Please try again.")
            continue
        break

    password_hash, salt = hash_password(password)
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO users (name, mobile, email, address, password_hash, salt, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (name, mobile, email, address, password_hash, salt, created_at),
        )
        conn.commit()
        print("\n[✓] Registration successful! You can now log in using your mobile number.")
        return True
    except sqlite3.IntegrityError:
        print("\n[!] A user with this mobile number is already registered.")
        return False
    finally:
        conn.close()


def login_user():
    """Authenticate a user with mobile number and password."""
    print("\n--- Login ---")
    mobile = normalize_mobile(input("Mobile Number: "))
    if not is_valid_mobile(mobile):
        print("  [!] Invalid mobile number format. Must be 10 digits.")
        return None

    password = prompt_password("Password: ")

    conn = get_connection()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE mobile = ?",
            (mobile,),
        ).fetchone()
    finally:
        conn.close()

    if user is None or not verify_password(password, user["password_hash"], user["salt"]):
        print("\n[!] Invalid mobile number or password.")
        return None

    print(f"\n[✓] Welcome back, {user['name']}!")
    return dict(user)


def view_profile(user):
    """Display the logged-in user's profile details."""
    conn = get_connection()
    try:
        fresh_user = conn.execute(
            "SELECT id, name, mobile, email, address, created_at FROM users WHERE id = ?",
            (user["id"],),
        ).fetchone()
        active_count = conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE user_id = ? AND status = 'Active'",
            (user["id"],),
        ).fetchone()[0]
        total_bookings = conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE user_id = ?",
            (user["id"],),
        ).fetchone()[0]
    finally:
        conn.close()

    if fresh_user is None:
        print("\n[!] Could not load profile.")
        return

    print("\n--- My Profile ---")
    print(f"  User ID        : {fresh_user['id']}")
    print(f"  Name           : {fresh_user['name']}")
    print(f"  Mobile Number  : {fresh_user['mobile']}")
    print(f"  Email          : {fresh_user['email']}")
    print(f"  Address        : {fresh_user['address']}")
    print(f"  Member Since   : {fresh_user['created_at']}")
    print(f"  Active Rentals : {active_count}")
    print(f"  Total Bookings : {total_bookings}")
