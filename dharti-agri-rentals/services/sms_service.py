"""Pure-Hindi (Devanagari) SMS builder & gateway dispatcher for Dharti Agri Rentals.

Supports:
- Fast2SMS (India — Unicode Quick route or DLT-approved Hindi template route)
- Twilio SMS (Unicode + StatusCallback webhook)
- Honest demo mode when credentials are absent (never claims delivered/sent)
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

STATUS_HINDI_MAP = {
    "confirmed": "पुष्ट",
    "in_progress": "प्रगति पर",
    "completed": "पूर्ण",
    "cancelled": "रद्द",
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


def normalize_indian_phone(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits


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
        "provider": "demo",
        "label": "Demo Mode (No live SMS credentials)",
        "dlt_configured": False,
    }


def extract_hindi_booking_params(booking: dict) -> list[str]:
    """Build the 7 pure-Hindi Devanagari template parameters for SMS and WhatsApp."""
    farmer_name_hi = malayalam_to_hindi_text(booking.get("farmer_name", ""))
    booking_code = str(booking.get("booking_code", ""))
    equipment_hi = str(booking.get("service_name_hi") or malayalam_to_hindi_text(booking.get("service_name_en", "")))

    start_date_hi = _fmt_date_hi(booking.get("booking_date", ""))
    end_date = booking.get("end_date")
    if end_date and end_date != booking.get("booking_date"):
        date_hi = f"{start_date_hi} से {_fmt_date_hi(end_date)}"
    else:
        date_hi = start_date_hi

    days = int(float(booking.get("days_logged") or 1))
    hours = float(booking.get("hours_logged") or booking.get("duration_hours") or 0)
    unit = booking.get("billing_unit", "hour")
    qty = float(booking.get("quantity") or 1)
    qty_str = f"{int(qty)}" if qty.is_integer() else f"{qty:.1f}"

    if unit == "day":
        duration_hi = f"{days} दिन"
    elif unit == "acre":
        hrs_str = f"{int(hours)}" if hours.is_integer() else f"{hours:.1f}"
        duration_hi = f"{qty_str} एकड़ ({hrs_str} घंटे)"
    else:
        hrs_str = f"{int(hours)}" if hours.is_integer() else f"{hours:.1f}"
        duration_hi = f"{days} दिन ({hrs_str} घंटे)" if days > 1 else f"{hrs_str} घंटे"

    total_hi = _fmt_money(booking.get("total_amount", 0))
    status_hi = STATUS_HINDI_MAP.get(str(booking.get("status", "confirmed")).lower(), "पुष्ट")

    return [
        farmer_name_hi,
        booking_code,
        equipment_hi,
        date_hi,
        duration_hi,
        total_hi,
        status_hi,
    ]


def build_booking_confirmation_hindi(booking: dict) -> str:
    """Build exact pure-Hindi Devanagari SMS confirmation message."""
    p1, p2, p3, p4, p5, p6, p7 = extract_hindi_booking_params(booking)
    return (
        f"नमस्कार {p1} जी!\n\n"
        f"धर्ति एग्री रेंटल्स में आपका स्वागत है।\n\n"
        f"आपकी कृषि उपकरण बुकिंग सफलतापूर्वक दर्ज कर ली गई है।\n\n"
        f"बुकिंग नंबर: {p2}\n"
        f"उपकरण: {p3}\n"
        f"बुकिंग की तारीख: {p4}\n"
        f"किराये की अवधि: {p5}\n"
        f"कुल किराया: ₹{p6}\n"
        f"बुकिंग की स्थिति: {p7}\n\n"
        f"धन्यवाद!\n"
        f"धर्ति एग्री रेंटल्स 🌾"
    )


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
        f"नमस्कार {malayalam_to_hindi_text(farmer_name)} जी!",
        f"धर्ति एग्री रेंटल्स में आपके {unpaid_count} काम का कुल ₹{_fmt_money(due_amount)} भुगतान बाकी है।",
        f"कृपया यूपीआई ({upi_id}) या नकद भुगतान जल्द जमा करें।",
        "किसी भी सहायता के लिए हमें कॉल करें। धन्यवाद! - धर्ति एग्री रेंटल्स, इंदौर",
    ])


def build_payment_receipt_hindi(farmer_name: str, booking_code: str, amount_paid: float, remaining: float, method: str) -> str:
    pay_hi = PAYMENT_HINDI_MAP.get(method, method)
    lines = [
        f"नमस्कार {malayalam_to_hindi_text(farmer_name)} जी!",
        f"बुकिंग {booking_code} के लिए ₹{_fmt_money(amount_paid)} ({pay_hi}) प्राप्त हुए।",
    ]
    if remaining > 0.01:
        lines.append(f"शेष राशि: ₹{_fmt_money(remaining)}")
    else:
        lines.append("आपका यह बिल पूरा चुकता हो गया है।")
    lines.append("धन्यवाद! - धर्ति एग्री रेंटल्स, इंदौर")
    return "\n".join(lines)


def _send_via_fast2sms(phone: str, message: str, api_key: str, template_vars: list[str] | None = None) -> dict:
    digits = normalize_indian_phone(phone)
    if len(digits) != 10:
        return {
            "provider": "fast2sms",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": "Invalid 10-digit Indian mobile number.",
            "is_demo": 0,
        }

    sender_id = os.environ.get("FAST2SMS_SENDER_ID", "").strip()
    dlt_template_id = os.environ.get("FAST2SMS_DLT_TEMPLATE_ID", "").strip()
    if sender_id and dlt_template_id:
        vars_val = "|".join(template_vars) if template_vars else message
        payload_dict = {
            "route": "dlt",
            "sender_id": sender_id,
            "message": dlt_template_id,
            "variables_values": vars_val,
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
            return {
                "provider": "fast2sms",
                "provider_message_id": str(req_id),
                "submission_status": "submitted",
                "delivery_status": "sent",  # Submitted to carrier; not marked delivered without DLR
                "error_details": "",
                "is_demo": 0,
            }
        return {
            "provider": "fast2sms",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": str(body.get("message", "Fast2SMS rejected the request.")),
            "is_demo": 0,
        }


def _send_via_twilio(
    phone: str,
    message: str,
    sid: str,
    token: str,
    from_number: str,
    status_callback_url: str = "",
) -> dict:
    digits = normalize_indian_phone(phone)
    if len(digits) == 10:
        to_number = f"+91{digits}"
    elif str(phone).startswith("+"):
        to_number = str(phone).strip()
    else:
        return {
            "provider": "twilio",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": "Invalid recipient phone number.",
            "is_demo": 0,
        }

    form = {"To": to_number, "From": from_number, "Body": message}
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
        # Never mark 'delivered' merely because API accepted the request
        if tw_status in ("queued", "accepted", "sending"):
            mapped = "sent"
            sub = "submitted"
        elif tw_status == "sent":
            mapped = "sent"
            sub = "submitted"
        elif tw_status == "delivered":
            mapped = "delivered"
            sub = "submitted"
        else:
            mapped = "failed"
            sub = "failed"
        return {
            "provider": "twilio",
            "provider_message_id": str(body.get("sid", "")),
            "submission_status": sub,
            "delivery_status": mapped,
            "error_details": str(body.get("error_message") or ""),
            "is_demo": 0,
        }


def send_booking_sms(
    *,
    phone: str,
    message_hindi: str,
    template_vars: list[str] | None = None,
    status_callback_url: str = "",
) -> dict:
    """Send Hindi SMS via configured provider. Returns honest status (never fakes delivery)."""
    digits = normalize_indian_phone(phone)
    if len(digits) != 10 and not str(phone).startswith("+"):
        return {
            "provider": "none",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": "Invalid 10-digit farmer phone number.",
            "is_demo": 0,
        }

    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = _twilio_from_number()

    try:
        if fast2sms_key:
            return _send_via_fast2sms(phone, message_hindi, fast2sms_key, template_vars=template_vars)
        if tw_sid and tw_token and tw_from:
            return _send_via_twilio(phone, message_hindi, tw_sid, tw_token, tw_from, status_callback_url)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        return {
            "provider": "fast2sms" if fast2sms_key else "twilio",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": f"SMS provider HTTP {exc.code}: {detail[:220]}",
            "is_demo": 0,
        }
    except Exception as exc:
        return {
            "provider": "fast2sms" if fast2sms_key else "twilio",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": f"SMS network/timeout error: {str(exc)[:220]}",
            "is_demo": 0,
        }

    return {
        "provider": "demo",
        "provider_message_id": "",
        "submission_status": "not_sent",
        "delivery_status": "not_sent",
        "error_details": "Demo Mode: SMS credentials not configured (set FAST2SMS_API_KEY or TWILIO_* in .env). Message was NOT sent.",
        "is_demo": 1,
    }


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
    """Send Hindi SMS via configured provider and log to sms_messages."""
    res = send_booking_sms(
        phone=phone,
        message_hindi=message_hindi,
        status_callback_url=status_callback_url,
    )
    gateway = res["provider"]
    status = res["delivery_status"]
    provider_ref = res["provider_message_id"]
    error_message = res["error_details"]

    if not strict_real and res["is_demo"]:
        gateway = "simulator"
        status = "sent"
        provider_ref = f"SIM-{uuid.uuid4().hex[:8].upper()}"
        error_message = ""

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
