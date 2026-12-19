"""Simple Hindi SMS formatter, Malayalam->Hindi converter, and pluggable gateway dispatcher.

Supports:
- Built-in simulator mode for existing customer/admin automated flows (when strict_real=False).
- Honest real-gateway mode for Call Center manual approval sends (when strict_real=True):
  NEVER claims 'sent' or 'delivered' unless Fast2SMS or Twilio confirms acceptance/delivery.
- Live Indian SMS via Fast2SMS (`FAST2SMS_API_KEY`, optional `FAST2SMS_SENDER_ID`, `FAST2SMS_DLT_TEMPLATE_ID`).
- Live SMS via Twilio (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` or `TWILIO_FROM_NUMBER`).
"""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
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

MALAYALAM_TO_DEVANAGARI = {
    "അ": "अ", "ആ": "आ", "ഇ": "इ", "ഈ": "ई", "ഉ": "उ", "ഊ": "ऊ",
    "ഋ": "ऋ", "എ": "ए", "ഏ": "ए", "ഐ": "ऐ", "ഒ": "ओ", "ഓ": "ओ", "ഔ": "औ",
    "ക": "क", "ഖ": "ख", "ഗ": "ग", "ഘ": "घ", "ങ": "ङ",
    "ച": "च", "ഛ": "छ", "ജ": "ज", "ഝ": "झ", "ഞ": "ञ",
    "ട": "ट", "ഠ": "ठ", "ഡ": "ड", "ഢ": "ढ", "ണ": "ण",
    "ത": "त", "ഥ": "थ", "ദ": "द", "ധ": "ध", "ന": "न",
    "പ": "प", "ഫ": "फ", "ബ": "ब", "ഭ": "भ", "മ": "म",
    "യ": "य", "ര": "र", "റ": "र", "ല": "ल", "ള": "ळ",
    "ഴ": "ज़", "വ": "व", "ശ": "श", "ഷ": "ष", "സ": "स", "ഹ": "ह",
    "ാ": "ा", "ി": "ि", "ീ": "ी", "ു": "ु", "ൂ": "ू",
    "ൃ": "ृ", "െ": "े", "േ": "े", "ൈ": "ै", "ൊ": "ो", "ോ": "ो", "ൗ": "ौ",
    "്": "्", "ം": "ं", "ഃ": "ः",
    "ൺ": "ण", "ൻ": "न", "ർ": "र", "ൽ": "ल", "ൾ": "ळ", "ൿ": "क",
    "\u200d": "", "\u200c": "",
}

MALAYALAM_PHRASE_MAP = {
    "ട്രാക്ടർ": "ट्रैक्टर",
    "റോട്ടവേറ്റർ": "रोटावेटर",
    "ഹാർവെസ്റ്റർ": "हार्वेस्टर",
    "സീഡ് ഡ്രിൽ": "सीड ड्रिल",
    "സ്ട്രോ റീപ്പർ": "स्ट्रॉ रीपर",
    "ബാറ്ററി സ്പ്രേയർ": "बैटरी स्प्रेयर",
    "വാട്ടർ പമ്പ്": "वॉटर पंप",
    "കേരളം": "केरल",
    "ഗ്രാമം": "गाँव",
    "പഞ്ചായത്ത്": "पंचायत",
    "ജില്ല": "जिला",
    "വീട്": "मकान",
    "സമീപം": "पास",
    "റോഡ്": "रोड",
    "നഗർ": "नगर",
}

MALAYALAM_RE = re.compile(r"[\u0D00-\u0D7F]")


def contains_malayalam(text: str) -> bool:
    return bool(text and MALAYALAM_RE.search(str(text)))


def _translate_via_api(text: str) -> str | None:
    google_key = os.environ.get("GOOGLE_TRANSLATE_API_KEY", "").strip()
    if google_key:
        try:
            url = f"https://translation.googleapis.com/language/translate/v2?key={urllib.parse.quote(google_key)}"
            payload = json.dumps({
                "q": text, "source": "ml", "target": "hi", "format": "text"
            }).encode("utf-8")
            req = urllib.request.Request(
                url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["data"]["translations"][0]["translatedText"]
        except Exception:
            pass

    libre_url = os.environ.get("LIBRETRANSLATE_URL", "").strip()
    if libre_url:
        try:
            endpoint = libre_url.rstrip("/") + "/translate"
            payload = json.dumps({
                "q": text, "source": "ml", "target": "hi", "format": "text"
            }).encode("utf-8")
            req = urllib.request.Request(
                endpoint, data=payload, headers={"Content-Type": "application/json"}, method="POST"
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("translatedText")
        except Exception:
            pass
    return None


def malayalam_to_hindi_text(text: str) -> str:
    raw = str(text or "").strip()
    if not raw or not contains_malayalam(raw):
        return raw

    translated = _translate_via_api(raw)
    if translated:
        return translated

    converted = raw
    for ml_word, hi_word in MALAYALAM_PHRASE_MAP.items():
        converted = converted.replace(ml_word, hi_word)
    transliterated = "".join(MALAYALAM_TO_DEVANAGARI.get(ch, ch) for ch in converted)
    return re.sub(r"्(?=\s|$|[,.])", "", transliterated)


def _fmt_date_hi(iso_date: str) -> str:
    try:
        dt = datetime.strptime(str(iso_date)[:10], "%Y-%m-%d")
        return dt.strftime("%d/%m/%Y")
    except ValueError:
        return str(iso_date)


def _fmt_money(amount: float) -> str:
    val = round(float(amount or 0), 2)
    if val.is_integer():
        return f"{int(val):,}"
    return f"{val:,.2f}"


def _twilio_from_number() -> str:
    return (
        os.environ.get("TWILIO_PHONE_NUMBER", "").strip()
        or os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    )


def get_sms_gateway_status() -> dict:
    """Return non-secret SMS gateway configuration status."""
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = _twilio_from_number()

    if fast2sms_key:
        return {
            "configured": True,
            "provider": "fast2sms",
            "label": "Fast2SMS (India)",
            "dlt_configured": bool(os.environ.get("FAST2SMS_DLT_TEMPLATE_ID", "").strip()),
        }
    if tw_sid and tw_token and tw_from:
        return {
            "configured": True,
            "provider": "twilio",
            "label": "Twilio SMS",
            "dlt_configured": False,
        }
    return {
        "configured": False,
        "provider": "simulator",
        "label": "Demo / Simulator (No live gateway keys)",
        "dlt_configured": False,
    }


def build_booking_confirmation_hindi(booking: dict) -> str:
    crop_hi = CROP_HINDI_MAP.get(booking.get("crop", ""), booking.get("crop", "फसल"))
    unit_hi = UNIT_HINDI_MAP.get(booking.get("billing_unit", ""), booking.get("billing_unit", ""))
    pay_hi = PAYMENT_HINDI_MAP.get(booking.get("payment_method", "COD"), "COD")
    qty = booking.get("quantity", 1)
    qty_str = f"{int(qty)}" if float(qty).is_integer() else f"{float(qty):.1f}"
    date_str = _fmt_date_hi(booking["booking_date"])

    raw_name = booking["farmer_name"]
    farmer_name_hi = malayalam_to_hindi_text(raw_name)

    addr_parts = [
        booking.get("address", ""),
        booking.get("village_name", ""),
        booking.get("panchayat", ""),
        booking.get("district", ""),
    ]
    addr_clean = ", ".join(p.strip() for p in addr_parts if p and str(p).strip())
    if booking.get("pin_code"):
        addr_clean = f"{addr_clean} - {str(booking['pin_code']).strip()}"
    addr_hi = malayalam_to_hindi_text(addr_clean)

    lines = [
        f"नमस्ते {farmer_name_hi} जी!",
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
    lines.append(f"पता/गाँव: {addr_hi} | फसल: {crop_hi} ({booking['land_acres']} एकड़)")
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


def detect_source_language(booking: dict) -> str:
    if (
        contains_malayalam(booking.get("farmer_name", ""))
        or contains_malayalam(booking.get("address", ""))
        or contains_malayalam(booking.get("field_notes", ""))
    ):
        return "Malayalam"
    return "English/Hindi"


def build_payment_reminder_hindi(farmer_name: str, due_amount: float, unpaid_count: int, upi_id: str = "dhartiagri@upi") -> str:
    return "\n".join([
        f"नमस्ते {malayalam_to_hindi_text(farmer_name)} जी!",
        f"धरती एग्री रेंटल्स में आपके {unpaid_count} काम का कुल ₹{_fmt_money(due_amount)} भुगतान बाकी है।",
        f"कृपया UPI ({upi_id}) या नकद भुगतान जल्द जमा करें।",
        "किसी भी सहायता के लिए हमें कॉल करें। धन्यवाद! - धरती एग्री रेंटल्स, इंदौर",
    ])


def build_payment_receipt_hindi(farmer_name: str, booking_code: str, amount_paid: float, remaining: float, method: str) -> str:
    pay_hi = PAYMENT_HINDI_MAP.get(method, method)
    lines = [
        f"नमस्ते {malayalam_to_hindi_text(farmer_name)} जी!",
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


def _send_via_fast2sms(phone: str, message: str, api_key: str) -> tuple[str, str, str]:
    digits = _normalize_indian_phone(phone)
    if len(digits) != 10:
        return ("failed", "", "Invalid 10-digit Indian mobile number.")

    sender_id = os.environ.get("FAST2SMS_SENDER_ID", "").strip()
    dlt_template_id = os.environ.get("FAST2SMS_DLT_TEMPLATE_ID", "").strip()
    if sender_id and dlt_template_id:
        payload_dict = {
            "route": "dlt",
            "sender_id": sender_id,
            "message": dlt_template_id,
            "variables_values": message,
            "flash": 0,
            "numbers": digits,
        }
    else:
        payload_dict = {
            "route": "q",
            "message": message,
            "language": "unicode",
            "flash": 0,
            "numbers": digits,
        }

    req = urllib.request.Request(
        "https://www.fast2sms.com/dev/bulkV2",
        data=json.dumps(payload_dict).encode("utf-8"),
        headers={
            "authorization": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        req_id = body.get("request_id", "")
        if isinstance(req_id, list):
            req_id = req_id[0] if req_id else ""
        if body.get("return"):
            return ("sent", str(req_id), "")
        return ("failed", "", str(body.get("message", "Fast2SMS rejected the request.")))


def _send_via_twilio(
    phone: str,
    message: str,
    sid: str,
    token: str,
    from_number: str,
    status_callback_url: str = "",
) -> tuple[str, str, str]:
    digits = _normalize_indian_phone(phone)
    to_number = f"+91{digits}" if len(digits) == 10 else str(phone).strip()
    form = {
        "To": to_number,
        "From": from_number,
        "Body": message,
    }
    if status_callback_url:
        form["StatusCallback"] = status_callback_url
    data = urllib.parse.urlencode(form).encode("utf-8")
    auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        data=data,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        tw_status = str(body.get("status", "queued")).lower()
        if tw_status in ("queued", "accepted", "sending"):
            mapped = "queued"
        elif tw_status == "sent":
            mapped = "sent"
        elif tw_status == "delivered":
            mapped = "delivered"
        else:
            mapped = "failed"
        return (mapped, str(body.get("sid", "")), str(body.get("error_message") or ""))


def dispatch_hindi_sms(
    conn,
    *,
    phone: str,
    name: str,
    message_hindi: str,
    message_type: str,
    booking_id: int | None = None,
    recipient_user_id: int | None = None,
    source_language: str = "English/Hindi",
    status_callback_url: str = "",
    strict_real: bool = False,
) -> dict:
    """Send Hindi SMS via configured provider and log to the shared sms_messages table."""
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = _twilio_from_number()

    gateway = "simulator"
    status = "not_sent" if strict_real else "sent"
    provider_ref = "" if strict_real else f"SIM-{uuid.uuid4().hex[:8].upper()}"
    error_message = (
        "No live SMS gateway configured. Set FAST2SMS_API_KEY or TWILIO_* variables in .env."
        if strict_real else ""
    )

    try:
        if fast2sms_key:
            gateway = "fast2sms"
            status, provider_ref, error_message = _send_via_fast2sms(phone, message_hindi, fast2sms_key)
        elif tw_sid and tw_token and tw_from:
            gateway = "twilio"
            status, provider_ref, error_message = _send_via_twilio(
                phone, message_hindi, tw_sid, tw_token, tw_from, status_callback_url
            )
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        status = "failed"
        provider_ref = ""
        error_message = f"HTTP {exc.code}: {detail[:200]}"
    except Exception as exc:  # pragma: no cover - network failure fallback
        status = "failed" if strict_real else "queued"
        provider_ref = "" if strict_real else f"ERR:{str(exc)[:60]}"
        error_message = str(exc)[:200]

    cur = conn.execute(
        """
        INSERT INTO sms_messages (
            booking_id, recipient_user_id, recipient_phone, recipient_name,
            message_type, message_hindi, source_language, target_language,
            gateway, status, provider_ref, error_message, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Hindi', ?, ?, ?, ?, datetime('now', 'localtime'))
        """,
        (
            booking_id,
            recipient_user_id,
            phone,
            name,
            message_type,
            message_hindi,
            source_language,
            gateway,
            status,
            provider_ref,
            error_message,
        ),
    )
    msg_id = cur.lastrowid
    row = conn.execute("SELECT * FROM sms_messages WHERE id = ?", (msg_id,)).fetchone()
    return dict(row)
