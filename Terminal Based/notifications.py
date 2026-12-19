"""Email (SMTP / simulated), mock Hindi SMS, and SQLite notification logging."""

import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage

from database import get_connection

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def _load_env_file(path=ENV_PATH):
    """Read key=value pairs from a local .env file without external libraries."""
    values = {}
    if not os.path.isfile(path):
        return values

    try:
        with open(path, "r", encoding="utf-8") as env_file:
            for raw_line in env_file:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue

                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]
                if key:
                    values[key] = value
    except OSError:
        return {}

    return values


def _get_setting(key, env_values, default=""):
    """Return a setting from OS environment variables, falling back to .env."""
    env_val = os.environ.get(key)
    if env_val is not None and env_val.strip() != "":
        return env_val.strip()
    return env_values.get(key, default).strip()


def _save_notification(user_id, booking_id, channel, recipient, subject, message, status):
    """Persist a notification log entry in SQLite."""
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO notifications (
                user_id, booking_id, channel, recipient, subject, message, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                booking_id,
                channel,
                recipient,
                subject,
                message,
                status,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _send_email(user, booking_id, subject, body):
    """Send an email via SMTP when configured, otherwise simulate it."""
    env_values = _load_env_file()
    smtp_host = _get_setting("SMTP_HOST", env_values)
    smtp_port_raw = _get_setting("SMTP_PORT", env_values, "587")
    smtp_user = _get_setting("SMTP_USER", env_values)
    smtp_password = _get_setting("SMTP_PASSWORD", env_values)
    smtp_from = _get_setting("SMTP_FROM", env_values, smtp_user or "noreply@agrirental.local")

    recipient = user["email"]
    status = "SIMULATED"
    error_note = None

    if smtp_host and smtp_user and smtp_password:
        try:
            smtp_port = int(smtp_port_raw)
            if "gmail.com" in smtp_host.lower():
                # Gmail displays 16-character App Passwords with spaces; strip them.
                smtp_password = smtp_password.replace(" ", "")

            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = smtp_from
            msg["To"] = recipient
            msg.set_content(body)

            context = ssl.create_default_context()
            if smtp_port == 465:
                with smtplib.SMTP_SSL(
                    smtp_host, smtp_port, timeout=15, context=context
                ) as server:
                    server.ehlo()
                    server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                    server.ehlo()
                    server.starttls(context=context)
                    server.ehlo()
                    server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            status = "SENT"
        except Exception as exc:
            status = "FAILED"
            error_note = f"{type(exc).__name__}: {exc}"

    _save_notification(
        user_id=user["id"],
        booking_id=booking_id,
        channel="EMAIL",
        recipient=recipient,
        subject=subject,
        message=body,
        status=status,
    )

    print("\n================ EMAIL NOTIFICATION ================")
    print(f"Status  : {status}")
    print(f"To      : {recipient}")
    print(f"Subject : {subject}")
    print("----------------------------------------------------")
    print(body)
    if error_note:
        print(f"Note    : SMTP delivery failed ({error_note}). Logged in database.")
    elif status == "SIMULATED":
        print("Note    : SMTP credentials not set. Email simulated and logged.")
    print("====================================================")


def _send_mock_hindi_sms(user, booking_id, message):
    """Display a mock Hindi SMS in the terminal and log it in SQLite."""
    mobile = user["mobile"]
    _save_notification(
        user_id=user["id"],
        booking_id=booking_id,
        channel="SMS",
        recipient=mobile,
        subject="Mock Hindi SMS",
        message=message,
        status="SIMULATED",
    )

    print("\n============== MOCK HINDI SMS ======================")
    print(f"To      : +91-{mobile}")
    print(f"Status  : SIMULATED")
    print("----------------------------------------------------")
    print(message)
    print("====================================================")


def send_booking_notifications(user, booking, equipment_item):
    """Send email and mock Hindi SMS notifications after a successful booking."""
    subject = f"Booking Confirmed (#{booking['id']}) - {equipment_item['name']}"
    email_body = (
        f"Dear {user['name']},\n\n"
        f"Your agricultural equipment booking is confirmed!\n\n"
        f"Booking ID   : #{booking['id']}\n"
        f"Equipment    : {equipment_item['name']} ({equipment_item['category']})\n"
        f"Booking Date : {booking['booking_date']}\n"
        f"End Date     : {booking['end_date']}\n"
        f"Duration     : {booking['duration_days']} day(s)\n"
        f"Total Cost   : Rs. {booking['total_cost']:.2f}\n"
        f"Status       : {booking['status']}\n\n"
        f"Thank you for using the Agricultural Equipment Rental System."
    )

    hindi_sms = (
        f"नमस्ते {user['name']} जी, आपकी बुकिंग #{booking['id']} पक्की हो गई है। "
        f"उपकरण: {equipment_item['name']}, तारीख: {booking['booking_date']} से "
        f"{booking['end_date']} ({booking['duration_days']} दिन), कुल किराया: "
        f"₹{booking['total_cost']:.2f}। कृषि उपकरण किराया प्रणाली से जुड़ने के लिए धन्यवाद!"
    )

    _send_email(user, booking["id"], subject, email_body)
    _send_mock_hindi_sms(user, booking["id"], hindi_sms)


def send_return_notifications(user, booking, equipment_item):
    """Send email and mock Hindi SMS confirmations after returning equipment."""
    subject = f"Equipment Returned (#{booking['id']}) - {equipment_item['name']}"
    email_body = (
        f"Dear {user['name']},\n\n"
        f"We confirm that you have returned the following equipment:\n\n"
        f"Booking ID  : #{booking['id']}\n"
        f"Equipment   : {equipment_item['name']} ({equipment_item['category']})\n"
        f"Returned On : {booking['returned_at']}\n"
        f"Total Cost  : Rs. {booking['total_cost']:.2f}\n"
        f"Status      : Returned\n\n"
        f"Thank you for returning the equipment on time."
    )

    hindi_sms = (
        f"नमस्ते {user['name']} जी, बुकिंग #{booking['id']} के तहत आपका उपकरण "
        f"{equipment_item['name']} सफलतापूर्वक वापस जमा कर लिया गया है। धन्यवाद!"
    )

    _send_email(user, booking["id"], subject, email_body)
    _send_mock_hindi_sms(user, booking["id"], hindi_sms)
