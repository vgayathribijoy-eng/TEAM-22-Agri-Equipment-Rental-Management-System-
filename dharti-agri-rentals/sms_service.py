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
    """Send Hindi SMS via configured provider (or simulator) and log to SQL."""
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = os.environ.get("TWILIO_FROM_NUMBER", "").strip()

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
        INSERT INTO sms_messages (
            booking_id, recipient_user_id, recipient_phone, recipient_name,
            message_type, message_hindi, gateway, status, provider_ref
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
    msg_id = cur.lastrowid
    row = conn.execute("SELECT * FROM sms_messages WHERE id = ?", (msg_id,)).fetchone()
    return dict(row)
