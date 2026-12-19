"""Official Meta WhatsApp Business Cloud API integration for Hindi Utility Templates."""

import json
import os
import urllib.error
import urllib.request

from services.sms_service import extract_hindi_booking_params, normalize_indian_phone


def get_whatsapp_gateway_status() -> dict:
    token = os.environ.get("META_WHATSAPP_ACCESS_TOKEN", "").strip()
    phone_id = os.environ.get("META_WHATSAPP_PHONE_NUMBER_ID", "").strip()
    template_name = os.environ.get("META_WHATSAPP_TEMPLATE_NAME", "dharti_booking_confirmation_hi").strip()
    template_lang = os.environ.get("META_WHATSAPP_TEMPLATE_LANG", "hi").strip() or "hi"

    missing = []
    if not token:
        missing.append("META_WHATSAPP_ACCESS_TOKEN")
    if not phone_id:
        missing.append("META_WHATSAPP_PHONE_NUMBER_ID")

    return {
        "configured": bool(token and phone_id),
        "provider": "meta_whatsapp" if (token and phone_id) else "demo",
        "template_name": template_name,
        "template_lang": template_lang,
        "missing": missing,
    }


def build_whatsapp_confirmation_hindi(booking: dict) -> str:
    """Build exact pure-Hindi Devanagari WhatsApp message preview matching Meta Utility Template."""
    p1, p2, p3, p4, p5, p6, p7 = extract_hindi_booking_params(booking)
    return (
        f"नमस्कार {p1} जी! 🌾\n\n"
        f"धर्ति एग्री रेंटल्स में आपका स्वागत है।\n\n"
        f"आपकी कृषि उपकरण बुकिंग की जानकारी नीचे दी गई है:\n\n"
        f"बुकिंग नंबर: {p2}\n"
        f"उपकरण का नाम: {p3}\n"
        f"बुकिंग की तारीख: {p4}\n"
        f"किराये की अवधि: {p5}\n"
        f"कुल किराया: ₹{p6}\n"
        f"बुकिंग की स्थिति: {p7}\n\n"
        f"आपकी बुकिंग के लिए धन्यवाद! 🙏\n\n"
        f"किसी भी सहायता के लिए हमसे संपर्क करें।\n\n"
        f"धर्ति एग्री रेंटल्स 🌱"
    )


def send_booking_whatsapp(
    *,
    phone: str,
    template_params: list[str],
    template_name: str | None = None,
    template_lang: str | None = None,
) -> dict:
    """Send Hindi Utility Template message via official Meta WhatsApp Business Cloud API."""
    digits = normalize_indian_phone(phone)
    if len(digits) == 10:
        to_wa = f"91{digits}"
    elif str(phone).lstrip("+").isdigit() and len(str(phone).lstrip("+")) >= 10:
        to_wa = str(phone).lstrip("+")
    else:
        return {
            "provider": "meta_whatsapp",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": "Invalid 10-digit WhatsApp phone number.",
            "is_demo": 0,
        }

    token = os.environ.get("META_WHATSAPP_ACCESS_TOKEN", "").strip()
    phone_number_id = os.environ.get("META_WHATSAPP_PHONE_NUMBER_ID", "").strip()
    api_version = os.environ.get("META_WHATSAPP_API_VERSION", "v21.0").strip() or "v21.0"
    tpl_name = (
        template_name
        or os.environ.get("META_WHATSAPP_TEMPLATE_NAME", "dharti_booking_confirmation_hi").strip()
        or "dharti_booking_confirmation_hi"
    )
    tpl_lang = (
        template_lang
        or os.environ.get("META_WHATSAPP_TEMPLATE_LANG", "hi").strip()
        or "hi"
    )

    if not token or not phone_number_id:
        return {
            "provider": "demo",
            "provider_message_id": "",
            "submission_status": "not_sent",
            "delivery_status": "not_sent",
            "error_details": (
                "Demo Mode: Meta WhatsApp Cloud API credentials not configured "
                "(set META_WHATSAPP_ACCESS_TOKEN & META_WHATSAPP_PHONE_NUMBER_ID in .env). "
                "Message was NOT sent."
            ),
            "is_demo": 1,
        }

    endpoint = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_wa,
        "type": "template",
        "template": {
            "name": tpl_name,
            "language": {"code": tpl_lang},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": str(val or "—")}
                        for val in template_params[:7]
                    ],
                }
            ],
        },
    }

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            messages = body.get("messages") or []
            wa_msg_id = str(messages[0].get("id", "")) if messages else ""
            if wa_msg_id:
                return {
                    "provider": "meta_whatsapp",
                    "provider_message_id": wa_msg_id,
                    "submission_status": "submitted",
                    "delivery_status": "sent",  # Only marked delivered/read via Meta webhook
                    "error_details": "",
                    "is_demo": 0,
                }
            return {
                "provider": "meta_whatsapp",
                "provider_message_id": "",
                "submission_status": "failed",
                "delivery_status": "failed",
                "error_details": "Meta WhatsApp API did not return a message ID.",
                "is_demo": 0,
            }
    except urllib.error.HTTPError as exc:
        raw_err = exc.read().decode("utf-8", errors="ignore")
        err_msg = raw_err[:240]
        try:
            parsed = json.loads(raw_err).get("error", {})
            code = parsed.get("code")
            msg = parsed.get("message", raw_err)
            if code == 132001:
                err_msg = f"WhatsApp template '{tpl_name}' ({tpl_lang}) is not approved or missing in Meta Business Manager."
            else:
                err_msg = f"Meta WhatsApp error {code or exc.code}: {msg}"
        except Exception:
            pass
        return {
            "provider": "meta_whatsapp",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": err_msg[:300],
            "is_demo": 0,
        }
    except Exception as exc:
        return {
            "provider": "meta_whatsapp",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": f"WhatsApp network/timeout error: {str(exc)[:220]}",
            "is_demo": 0,
        }
