"""Multilingual Malayalam-to-Hindi SMS builder and real SMS gateway dispatcher.

Supports:
- Twilio SMS API (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`)
- Fast2SMS Indian Gateway (`FAST2SMS_API_KEY`, optional `FAST2SMS_SENDER_ID`, `FAST2SMS_DLT_TEMPLATE_ID`)
- Safe Malayalam -> Devanagari (Hindi script) conversion for names, villages, and addresses
- Honest delivery tracking: NEVER marks a message as 'sent' or 'delivered' unless
  an external SMS gateway explicitly confirms acceptance or delivery.
"""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime


# Malayalam to Devanagari character mapping (preserves proper nouns & Kerala place names)
MALAYALAM_TO_DEVANAGARI = {
    # Independent vowels
    "അ": "अ", "ആ": "आ", "ഇ": "इ", "ഈ": "ई", "ഉ": "उ", "ഊ": "ऊ",
    "ഋ": "ऋ", "എ": "ए", "ഏ": "ए", "ഐ": "ऐ", "ഒ": "ओ", "ഓ": "ओ", "ഔ": "औ",
    # Consonants
    "ക": "क", "ഖ": "ख", "ഗ": "ग", "ഘ": "घ", "ങ": "ङ",
    "ച": "च", "ഛ": "छ", "ജ": "ज", "ഝ": "झ", "ഞ": "ञ",
    "ട": "ट", "ഠ": "ठ", "ഡ": "ड", "ഢ": "ढ", "ണ": "ण",
    "ത": "त", "ഥ": "थ", "ദ": "द", "ധ": "ध", "ന": "न",
    "പ": "प", "ഫ": "फ", "ബ": "ब", "ഭ": "भ", "മ": "म",
    "യ": "य", "ര": "र", "റ": "र", "ല": "ल", "ള": "ळ",
    "ഴ": "ज़", "വ": "व", "ശ": "श", "ഷ": "ष", "സ": "स", "ഹ": "ह",
    # Vowel signs (matras)
    "ാ": "ा", "ി": "ि", "ീ": "ी", "ു": "ु", "ൂ": "ू",
    "ൃ": "ृ", "െ": "े", "േ": "े", "ൈ": "ै", "ൊ": "ो", "ോ": "ो", "ൗ": "ौ",
    # Signs & chillu letters
    "്": "्", "ം": "ं", "ഃ": "ः",
    "ൺ": "ण", "ൻ": "न", "ർ": "र", "ൽ": "ल", "ൾ": "ळ", "ൿ": "क",
    # Zero-width joiners stripped cleanly for SMS rendering
    "\u200d": "", "\u200c": "",
}

# Common Malayalam agricultural/booking phrases -> natural Hindi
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

EQUIPMENT_HINDI_MAP = {
    "Tractor": "ट्रैक्टर (Tractor)",
    "Rotavator": "रोटावेटर (Rotavator)",
    "Harvester": "हार्वेस्टर (Harvester)",
    "Seed Drill": "सीड ड्रिल (Seed Drill)",
    "Straw Reaper": "स्ट्रॉ रीपर (Straw Reaper)",
    "Battery Sprayer": "बैटरी स्प्रेयर (Battery Sprayer)",
    "Water Pump": "वॉटर पंप (Water Pump)",
}

MALAYALAM_RE = re.compile(r"[\u0D00-\u0D7F]")


def contains_malayalam(text: str) -> bool:
    return bool(text and MALAYALAM_RE.search(str(text)))


def _translate_via_api(text: str) -> str | None:
    """Optional external translation API for full Malayalam -> Hindi sentences."""
    google_key = os.environ.get("GOOGLE_TRANSLATE_API_KEY", "").strip()
    if google_key:
        try:
            url = f"https://translation.googleapis.com/language/translate/v2?key={urllib.parse.quote(google_key)}"
            payload = json.dumps({
                "q": text,
                "source": "ml",
                "target": "hi",
                "format": "text",
            }).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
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
                "q": text,
                "source": "ml",
                "target": "hi",
                "format": "text",
            }).encode("utf-8")
            req = urllib.request.Request(
                endpoint,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("translatedText")
        except Exception:
            pass

    return None


def malayalam_to_hindi_text(text: str) -> str:
    """Convert Malayalam text into readable Hindi (Devanagari script)."""
    raw = str(text or "").strip()
    if not raw or not contains_malayalam(raw):
        return raw

    # Try external translation API first if configured
    translated = _translate_via_api(raw)
    if translated:
        return translated

    # Replace known agricultural & address words first
    converted = raw
    for ml_word, hi_word in MALAYALAM_PHRASE_MAP.items():
        converted = converted.replace(ml_word, hi_word)

    # Transliterate remaining Malayalam characters into Devanagari
    transliterated = "".join(MALAYALAM_TO_DEVANAGARI.get(ch, ch) for ch in converted)
    # Clean word-final halant (Malayalam chandrakkala) so names like Rajesh render naturally as राजेश instead of राजेष्
    transliterated = re.sub(r"्(?=\s|$|[,.])", "", transliterated)
    return transliterated


def normalize_indian_phone(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits


def format_date_display(iso_date: str) -> str:
    if not iso_date:
        return "—"
    try:
        dt = datetime.strptime(str(iso_date)[:10], "%Y-%m-%d")
        return dt.strftime("%d-%m-%Y")
    except ValueError:
        return str(iso_date)


def format_inr(amount) -> str:
    try:
        val = round(float(amount or 0), 2)
    except (TypeError, ValueError):
        return "0"
    if val.is_integer():
        return f"{int(val):,}"
    return f"{val:,.2f}"


def get_sms_config_status() -> dict:
    """Report which SMS gateway is configured without exposing secrets."""
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = os.environ.get("TWILIO_PHONE_NUMBER", "").strip() or os.environ.get(
        "TWILIO_FROM_NUMBER", ""
    ).strip()

    if fast2sms_key:
        return {
            "configured": True,
            "provider": "fast2sms",
            "label": "Fast2SMS (India)",
            "dlt_configured": bool(os.environ.get("FAST2SMS_DLT_TEMPLATE_ID", "").strip()),
            "missing": [],
        }

    if tw_sid and tw_token and tw_from:
        return {
            "configured": True,
            "provider": "twilio",
            "label": "Twilio SMS",
            "dlt_configured": False,
            "missing": [],
        }

    missing = []
    if not tw_sid:
        missing.append("TWILIO_ACCOUNT_SID")
    if not tw_token:
        missing.append("TWILIO_AUTH_TOKEN")
    if not tw_from:
        missing.append("TWILIO_PHONE_NUMBER")

    return {
        "configured": False,
        "provider": "none",
        "label": "Not Configured (Preview Only)",
        "dlt_configured": False,
        "missing": missing,
    }


def build_hindi_booking_sms(booking: dict) -> tuple[str, str]:
    """Generate the standardized Hindi (Devanagari) booking confirmation SMS.

    Returns (message_hindi, source_language_label).
    """
    raw_name = booking.get("name", "")
    raw_address_parts = [
        booking.get("address", ""),
        booking.get("village", ""),
        booking.get("panchayat", ""),
        booking.get("district", ""),
    ]
    raw_address = ", ".join(p.strip() for p in raw_address_parts if p and str(p).strip())
    pin_code = str(booking.get("pin_code", "")).strip()
    if pin_code:
        raw_address = f"{raw_address} - {pin_code}" if raw_address else pin_code

    raw_equipment = booking.get("equipment", "")
    has_malayalam = (
        contains_malayalam(raw_name)
        or contains_malayalam(raw_address)
        or contains_malayalam(booking.get("notes", ""))
    )

    farmer_name_hi = malayalam_to_hindi_text(raw_name)
    address_hi = malayalam_to_hindi_text(raw_address) or "उपलब्ध नहीं"
    equipment_hi = EQUIPMENT_HINDI_MAP.get(raw_equipment, malayalam_to_hindi_text(raw_equipment))

    start_date = format_date_display(booking.get("start_date") or booking.get("date"))
    end_date = format_date_display(booking.get("end_date") or booking.get("start_date") or booking.get("date"))
    days = int(booking.get("number_of_days") or 1)
    total_amount = format_inr(booking.get("total_amount") or 0)
    booking_code = booking.get("booking_code") or f"DF-{int(booking.get('id') or 0):04d}"

    message = (
        f"नमस्ते {farmer_name_hi},\n\n"
        f"आपकी धर्तीफ्लो कृषि उपकरण बुकिंग सफलतापूर्वक दर्ज कर ली गई है।\n\n"
        f"बुकिंग आईडी: {booking_code}\n"
        f"उपकरण: {equipment_hi}\n"
        f"पता: {address_hi}\n"
        f"बुकिंग शुरू होने की तारीख: {start_date}\n"
        f"किराये की अवधि: {days} दिन\n"
        f"समाप्ति की तारीख: {end_date}\n"
        f"कुल किराया: ₹{total_amount}\n\n"
        f"धन्यवाद!\n"
        f"DhartiFlow टीम"
    )

    source_lang = "Malayalam" if has_malayalam else "English/Hindi"
    return message, source_lang


def _send_via_fast2sms(phone: str, message: str, api_key: str) -> dict:
    digits = normalize_indian_phone(phone)
    if len(digits) != 10:
        return {
            "provider": "fast2sms",
            "delivery_status": "failed",
            "provider_sid": "",
            "error_message": "Invalid 10-digit Indian mobile number.",
        }

    sender_id = os.environ.get("FAST2SMS_SENDER_ID", "").strip()
    dlt_template_id = os.environ.get("FAST2SMS_DLT_TEMPLATE_ID", "").strip()

    if sender_id and dlt_template_id:
        payload = {
            "route": "dlt",
            "sender_id": sender_id,
            "message": dlt_template_id,
            "variables_values": message,
            "flash": 0,
            "numbers": digits,
        }
    else:
        # Quick Transactional Unicode route (for testing/accounts approved for Quick SMS)
        payload = {
            "route": "q",
            "message": message,
            "language": "unicode",
            "flash": 0,
            "numbers": digits,
        }

    req = urllib.request.Request(
        "https://www.fast2sms.com/dev/bulkV2",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "authorization": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if body.get("return"):
                req_id = body.get("request_id", "")
                if isinstance(req_id, list):
                    req_id = req_id[0] if req_id else ""
                return {
                    "provider": "fast2sms",
                    "delivery_status": "sent",
                    "provider_sid": str(req_id),
                    "error_message": "",
                }
            return {
                "provider": "fast2sms",
                "delivery_status": "failed",
                "provider_sid": "",
                "error_message": str(body.get("message", "Fast2SMS rejected the request.")),
            }
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        return {
            "provider": "fast2sms",
            "delivery_status": "failed",
            "provider_sid": "",
            "error_message": f"Fast2SMS HTTP {exc.code}: {detail[:200]}",
        }
    except Exception as exc:
        return {
            "provider": "fast2sms",
            "delivery_status": "failed",
            "provider_sid": "",
            "error_message": f"Fast2SMS error: {str(exc)[:200]}",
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
            "delivery_status": "failed",
            "provider_sid": "",
            "error_message": "Invalid recipient phone number.",
        }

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

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            twilio_status = str(body.get("status", "queued")).lower()
            # Map Twilio status honestly (never upgrade 'queued' to 'delivered')
            if twilio_status in ("queued", "accepted", "sending"):
                mapped = "queued"
            elif twilio_status == "sent":
                mapped = "sent"
            elif twilio_status == "delivered":
                mapped = "delivered"
            else:
                mapped = "failed"
            return {
                "provider": "twilio",
                "delivery_status": mapped,
                "provider_sid": str(body.get("sid", "")),
                "error_message": str(body.get("error_message") or ""),
            }
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        return {
            "provider": "twilio",
            "delivery_status": "failed",
            "provider_sid": "",
            "error_message": f"Twilio HTTP {exc.code}: {detail[:220]}",
        }
    except Exception as exc:
        return {
            "provider": "twilio",
            "delivery_status": "failed",
            "provider_sid": "",
            "error_message": f"Twilio error: {str(exc)[:220]}",
        }


def send_sms(phone: str, message: str, status_callback_url: str = "") -> dict:
    """Attempt to dispatch SMS via configured provider.

    If no SMS credentials are configured, returns delivery_status='not_sent'
    and NEVER falsely reports 'sent' or 'delivered'.
    """
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = os.environ.get("TWILIO_PHONE_NUMBER", "").strip() or os.environ.get(
        "TWILIO_FROM_NUMBER", ""
    ).strip()

    if fast2sms_key:
        return _send_via_fast2sms(phone, message, fast2sms_key)

    if tw_sid and tw_token and tw_from:
        return _send_via_twilio(phone, message, tw_sid, tw_token, tw_from, status_callback_url)

    return {
        "provider": "none",
        "delivery_status": "not_sent",
        "provider_sid": "",
        "error_message": (
            "No SMS gateway configured. Add TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and "
            "TWILIO_PHONE_NUMBER (or FAST2SMS_API_KEY) to your .env file to send real SMS."
        ),
    }
