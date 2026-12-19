"""Simple Hindi SMS formatter and pluggable gateway dispatcher.

Supports:
- Built-in simulator mode (default): records every outgoing Hindi SMS into
  the `sms_messages` SQL table with status='sent' so admins and customers can
  immediately inspect the exact message dispatched to the farmer's phone.
- Live Indian SMS via Fast2SMS (`FAST2SMS_API_KEY`).
- Live SMS via Twilio (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`).
"""

import json
import os
import urllib.parse
import urllib.request
import base64
import uuid
from datetime import datetime


CROP_HINDI_MAP = {
    "Soybean": "सोयाबीन",
    "Wheat": "गेहूं",
    "Gram (Chana)": "चना",
    "Garlic": "लहसुन",
    "Potato": "आलू",
    "Vegetables": "सब्जी",
    "Other": "अन्य फसल",
}

UNIT_HINDI_MAP = {
    "hour": "घंटे",
    "acre": "एकड़",
    "day": "दिन",
}

PAYMENT_HINDI_MAP = {
    "UPI": "UPI (ऑनलाइन)",
    "COD": "COD (काम के बाद नकद)",
}


def _fmt_date_hi(iso_date: str) -> str:
    try:
        dt = datetime.strptime(iso_date, "%Y-%m-%d")
        return dt.strftime("%d/%m/%Y")
    except ValueError:
        return iso_date


def _fmt_money(amount: float) -> str:
    val = round(float(amount or 0), 2)
    if val.is_integer():
        return f"{int(val):,}"
    return f"{val:,.2f}"


def build_booking_confirmation_hindi(booking: dict) -> str:
    crop_hi = CROP_HINDI_MAP.get(booking.get("crop", ""), booking.get("crop", "फसल"))
    unit_hi = UNIT_HINDI_MAP.get(booking.get("billing_unit", ""), booking.get("billing_unit", ""))
    pay_hi = PAYMENT_HINDI_MAP.get(booking.get("payment_method", "COD"), "COD")
    qty = booking.get("quantity", 1)
    qty_str = f"{int(qty)}" if float(qty).is_integer() else f"{float(qty):.1f}"
    date_str = _fmt_date_hi(booking["booking_date"])

    lines = [
        f"नमस्ते {booking['farmer_name']} जी!",
        "धरती एग्री रेंटल्स में आपकी बुकिंग पक्की हो गई है।",
        f"बुकिंग नं: {booking['booking_code']}",
        f"मशीन: {booking['service_name_hi']} ({booking['unit_code']})",
    ]
    if booking.get("coupled_tractor_code"):
        lines.append(f"ट्रैक्टर: {booking['coupled_tractor_code']}")
    if booking.get("billing_unit") == "day" and booking.get("end_date") and booking["end_date"] != booking["booking_date"]:
        lines.append(f"तारीख: {date_str} से {_fmt_date_hi(booking['end_date'])} ({qty_str} {unit_hi})")
    else:
        lines.append(f"तारीख: {date_str} | समय: {booking['start_time']} से {booking['end_time']}")
    lines.append(f"गाँव: {booking['village_name']} | फसल: {crop_hi} ({booking['land_acres']} एकड़)")
    if booking.get("operator_name"):
        lines.append(f"ऑपरेटर: {booking['operator_name']} ({booking['operator_phone']})")
    else:
        lines.append("उपकरण: स्टोर से ले जाएं (वापसी पर जमा राशि लौटाई जाएगी)")

    deposit = float(booking.get("deposit_amount") or 0)
    if deposit > 0:
        lines.append(f"किराया: ₹{_fmt_money(booking['subtotal'])} + जमा: ₹{_fmt_money(deposit)} = कुल ₹{_fmt_money(booking['total_amount'])}")
    else:
        lines.append(f"कुल राशि: ₹{_fmt_money(booking['total_amount'])} ({qty_str} {unit_hi})")
    lines.append(f"भुगतान: {pay_hi}")
    lines.append("धन्यवाद! - धरती एग्री रेंटल्स, इंदौर")
    return "\n".join(lines)


def build_payment_reminder_hindi(farmer_name: str, due_amount: float, unpaid_count: int, upi_id: str = "dhartiagri@upi") -> str:
    return "\n".join([
        f"नमस्ते {farmer_name} जी!",
        f"धरती एग्री रेंटल्स में आपके {unpaid_count} काम का कुल ₹{_fmt_money(due_amount)} भुगतान बाकी है।",
        f"कृपया UPI ({upi_id}) या नकद भुगतान जल्द जमा करें।",
        "किसी भी सहायता के लिए हमें कॉल करें। धन्यवाद! - धरती एग्री रेंटल्स, इंदौर",
    ])


def build_payment_receipt_hindi(farmer_name: str, booking_code: str, amount_paid: float, remaining: float, method: str) -> str:
    pay_hi = PAYMENT_HINDI_MAP.get(method, method)
    lines = [
        f"नमस्ते {farmer_name} जी!",
        f"बुकिंग {booking_code} के लिए ₹{_fmt_money(amount_paid)} ({pay_hi}) प्राप्त हुए।",
    ]
    if remaining > 0.01:
        lines.append(f"शेष राशि: ₹{_fmt_money(remaining)}")
    else:
        lines.append("आपका यह बिल पूरा चुकता हो गया है।")
    lines.append("धन्यवाद! - धरती एग्री रेंटल्स, इंदौर")
    return "\n".join(lines)


def build_booking_update_hindi(farmer_name: str, booking_code: str, event: str, booking_date: str, start_time: str = "", end_time: str = "") -> str:
    date_str = _fmt_date_hi(booking_date)
    if event == "cancelled":
        body = f"आपकी बुकिंग {booking_code} ({date_str}) रद्द कर दी गई है।"
    elif event == "rescheduled":
        body = f"आपकी बुकिंग {booking_code} का समय बदलकर {date_str} ({start_time}–{end_time}) कर दिया गया है।"
    else:
        body = f"बुकिंग {booking_code} ({date_str}) के लिए अपडेट: {event}"
    return "\n".join([f"नमस्ते {farmer_name} जी!", body, "धरती एग्री रेंटल्स, इंदौर"])


def _normalize_indian_phone(phone: str) -> str:
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits


def _send_via_fast2sms(phone: str, message: str, api_key: str) -> tuple[str, str]:
    digits = _normalize_indian_phone(phone)
    payload = json.dumps({
        "route": "q",
        "message": message,
        "language": "unicode",
        "flash": 0,
        "numbers": digits,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://www.fast2sms.com/dev/bulkV2",
        data=payload,
        headers={
            "authorization": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        req_id = str(body.get("request_id", ""))
        return ("sent" if body.get("return") else "failed", req_id)


def _send_via_twilio(phone: str, message: str, sid: str, token: str, from_number: str) -> tuple[str, str]:
    digits = _normalize_indian_phone(phone)
    to_number = f"+91{digits}" if len(digits) == 10 else phone
    data = urllib.parse.urlencode({
        "To": to_number,
        "From": from_number,
        "Body": message,
    }).encode("utf-8")
    auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        data=data,
        headers={"Authorization": f"Basic {auth}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        return ("sent", str(body.get("sid", "")))


def dispatch_hindi_sms(
    conn,
    *,
    phone: str,
    name: str,
    message_hindi: str,
    message_type: str,
    booking_id: int | None = None,
    recipient_user_id: int | None = None,
) -> dict:
<<<<<<< HEAD
    """Send Hindi SMS via configured provider (or simulator) and log to SQL."""
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
=======
    """Send Hindi SMS via configured provider (or simulator) and log to SQL, preventing duplicates."""
    if booking_id is not None:
        dup = conn.execute(
            """
            SELECT * FROM notifications
            WHERE booking_id = ? AND channel = 'SMS' AND recipient = ?
              AND message_type = ? AND message = ?
              AND created_at >= datetime('now', 'localtime', '-60 seconds')
            ORDER BY id DESC LIMIT 1
            """,
            (booking_id, phone, message_type, message_hindi),
        ).fetchone()
        if dup:
            d = dict(dup)
            d["recipient_phone"] = d["recipient"]
            d["message_hindi"] = d["message"]
            return d

    fast2sms_key = get_setting("FAST2SMS_API_KEY")
    tw_sid = get_setting("TWILIO_ACCOUNT_SID")
    tw_token = get_setting("TWILIO_AUTH_TOKEN")
    tw_from = get_setting("TWILIO_FROM_NUMBER")
>>>>>>> 4133cb0 (feat: change in the ui and features)

    gateway = "simulator"
    status = "sent"
    provider_ref = f"SIM-{uuid.uuid4().hex[:8].upper()}"

    try:
        if fast2sms_key:
            gateway = "fast2sms"
            status, provider_ref = _send_via_fast2sms(phone, message_hindi, fast2sms_key)
        elif tw_sid and tw_token and tw_from:
            gateway = "twilio"
            status, provider_ref = _send_via_twilio(phone, message_hindi, tw_sid, tw_token, tw_from)
    except Exception as exc:  # pragma: no cover - network failure fallback
        status = "queued"
        provider_ref = f"ERR:{str(exc)[:60]}"

    cur = conn.execute(
        """
        INSERT INTO notifications (
            booking_id, recipient_user_id, channel, recipient, recipient_name,
            message_type, subject, message, gateway, status, provider_ref
        ) VALUES (?, ?, 'SMS', ?, ?, ?, 'Hindi SMS', ?, ?, ?, ?)
        """,
        (
            booking_id,
            recipient_user_id,
            phone,
            name,
            message_type,
            message_hindi,
            gateway,
            status,
            provider_ref,
        ),
    )
<<<<<<< HEAD
    msg_id = cur.lastrowid
    row = conn.execute("SELECT * FROM sms_messages WHERE id = ?", (msg_id,)).fetchone()
    return dict(row)
=======
    row = dict(conn.execute("SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,)).fetchone())
    row["recipient_phone"] = row["recipient"]
    row["message_hindi"] = row["message"]
    return row


def build_booking_confirmation_email(booking: dict) -> tuple[str, str]:
    """Build subject and plain-text body for a booking confirmation email."""
    subject = f"Booking Confirmed ({booking['booking_code']}) - {booking['service_name_en']} | Dharti Agri Rentals"
    date_line = (
        f"{_fmt_date_hi(booking['booking_date'])} to {_fmt_date_hi(booking['end_date'])}"
        if booking.get("end_date") and booking["end_date"] != booking["booking_date"]
        else f"{_fmt_date_hi(booking['booking_date'])} ({booking['start_time']} - {booking['end_time']})"
    )
    lines = [
        f"Namaste {booking['farmer_name']} ji,",
        "",
        "Your booking at Dharti Agri Rentals (Indore) is CONFIRMED! (आपकी बुकिंग पक्की हो गई है!)",
        "",
        f"Booking Code : {booking['booking_code']}",
        f"Service      : {booking['service_name_en']} ({booking['unit_code']})",
    ]
    if booking.get("coupled_tractor_code"):
        lines.append(f"Tractor      : {booking['coupled_tractor_code']}")
    lines.extend([
        f"Schedule     : {date_line}",
        f"Village      : {booking['village_name']}",
        f"Crop         : {booking['crop']} ({booking['land_acres']} acres)",
    ])
    if booking.get("operator_name"):
        lines.append(f"Operator     : {booking['operator_name']} ({booking['operator_phone']})")
    lines.extend([
        f"Total Amount : Rs. {_fmt_money(booking['total_amount'])} ({booking['payment_method']} - {booking['payment_status'].upper()})",
        "",
        "--- Hindi Confirmation ---",
        build_booking_confirmation_hindi(booking),
        "",
        "Thank you! - Dharti Agri Rentals, Indore",
    ])
    return subject, "\n".join(lines)


def build_payment_receipt_email(
    farmer_name: str,
    booking_code: str,
    amount_paid: float,
    remaining: float,
    method: str,
) -> tuple[str, str]:
    """Build subject and body for a payment receipt email."""
    subject = f"Payment Receipt ({booking_code}) - Rs. {_fmt_money(amount_paid)} | Dharti Agri Rentals"
    lines = [
        f"Namaste {farmer_name} ji,",
        "",
        f"We have received Rs. {_fmt_money(amount_paid)} via {method} for booking {booking_code}.",
        f"Remaining Balance: Rs. {_fmt_money(remaining)}" if remaining > 0.01 else "Status: Fully Paid (बिल पूरा चुकता हो गया है).",
        "",
        build_payment_receipt_hindi(farmer_name, booking_code, amount_paid, remaining, method),
    ]
    return subject, "\n".join(lines)


def dispatch_email(
    conn,
    *,
    email: str,
    name: str,
    subject: str,
    body: str,
    message_type: str,
    booking_id: int | None = None,
    recipient_user_id: int | None = None,
) -> dict:
    """Send an email via SMTP when configured in env/.env, otherwise simulate and log."""
    recipient = (email or "").strip()
    if booking_id is not None and recipient:
        dup = conn.execute(
            """
            SELECT * FROM notifications
            WHERE booking_id = ? AND channel = 'EMAIL' AND recipient = ?
              AND message_type = ? AND subject = ?
              AND created_at >= datetime('now', 'localtime', '-60 seconds')
            ORDER BY id DESC LIMIT 1
            """,
            (booking_id, recipient, message_type, subject),
        ).fetchone()
        if dup:
            d = dict(dup)
            d["recipient_email"] = d["recipient"]
            d["error_note"] = d["provider_ref"]
            return d

    smtp_host = get_setting("SMTP_HOST")
    smtp_port_raw = get_setting("SMTP_PORT", "587")
    smtp_user = get_setting("SMTP_USER")
    smtp_password = get_setting("SMTP_PASSWORD")
    smtp_from = get_setting("SMTP_FROM", smtp_user or "noreply@dhartiagri.local")

    status = "SIMULATED"
    error_note = ""

    if not recipient:
        status = "SKIPPED"
        error_note = "No email address provided."
    elif smtp_host and smtp_user and smtp_password:
        try:
            smtp_port = int(smtp_port_raw)
            if "gmail.com" in smtp_host.lower():
                smtp_password = smtp_password.replace(" ", "")

            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = smtp_from
            msg["To"] = recipient
            msg.set_content(body)

            context = ssl.create_default_context()
            if smtp_port == 465:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15, context=context) as server:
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

    cur = conn.execute(
        """
        INSERT INTO notifications (
            booking_id, recipient_user_id, channel, recipient, recipient_name,
            message_type, subject, message, gateway, status, provider_ref
        ) VALUES (?, ?, 'EMAIL', ?, ?, ?, ?, ?, 'smtp', ?, ?)
        """,
        (
            booking_id,
            recipient_user_id,
            recipient or "not-provided",
            name,
            message_type,
            subject,
            body,
            status,
            error_note,
        ),
    )
    row = dict(conn.execute("SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,)).fetchone())
    row["recipient_email"] = row["recipient"]
    row["error_note"] = row["provider_ref"]
    return row
>>>>>>> 4133cb0 (feat: change in the ui and features)
