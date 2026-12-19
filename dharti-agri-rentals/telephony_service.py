"""Cloud telephony service for real browser-based phone calls using Twilio Voice."""

import base64
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request


def _has_twilio_sdk() -> bool:
    try:
        import twilio  # noqa: F401
        return True
    except ImportError:
        return False


def _twilio_phone_number() -> str:
    return (
        os.environ.get("TWILIO_PHONE_NUMBER", "").strip()
        or os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    )


def get_telephony_config_status() -> dict:
    account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    phone_number = _twilio_phone_number()
    api_key = os.environ.get("TWILIO_API_KEY", "").strip()
    api_secret = os.environ.get("TWILIO_API_SECRET", "").strip()
    twiml_app_sid = os.environ.get("TWILIO_TWIML_APP_SID", "").strip()
    client_identity = os.environ.get("TWILIO_CLIENT_IDENTITY", "executive").strip() or "executive"

    missing = []
    if not account_sid:
        missing.append("TWILIO_ACCOUNT_SID")
    if not auth_token:
        missing.append("TWILIO_AUTH_TOKEN")
    if not phone_number:
        missing.append("TWILIO_PHONE_NUMBER")
    if not api_key:
        missing.append("TWILIO_API_KEY")
    if not api_secret:
        missing.append("TWILIO_API_SECRET")
    if not twiml_app_sid:
        missing.append("TWILIO_TWIML_APP_SID")

    sdk_installed = _has_twilio_sdk()
    webhooks_ready = bool(account_sid and auth_token and phone_number)
    browser_voice_ready = not missing and sdk_installed

    return {
        "configured": browser_voice_ready,
        "webhooks_ready": webhooks_ready,
        "sdk_installed": sdk_installed,
        "provider": "twilio" if (webhooks_ready or browser_voice_ready) else "demo",
        "business_number": phone_number,
        "client_identity": client_identity,
        "validate_signatures": os.environ.get("TWILIO_VALIDATE_SIGNATURES", "true").lower() != "false",
        "missing": missing,
    }


def verify_twilio_signature(url: str, form_params: dict, signature: str) -> bool:
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    validate = os.environ.get("TWILIO_VALIDATE_SIGNATURES", "true").lower() != "false"
    if not validate:
        return True
    if not auth_token or not signature:
        return False

    payload = url
    for key in sorted(form_params.keys()):
        payload += key + str(form_params[key])

    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, signature.strip())


def generate_voice_access_token(identity: str | None = None) -> tuple[dict | None, str | None]:
    status = get_telephony_config_status()
    if not status["sdk_installed"]:
        return None, "Install Twilio SDK first: pip install -r requirements.txt"
    if status["missing"]:
        return None, f"Missing Twilio settings in .env: {', '.join(status['missing'])}"

    from twilio.jwt.access_token import AccessToken
    from twilio.jwt.access_token.grants import VoiceGrant

    account_sid = os.environ["TWILIO_ACCOUNT_SID"].strip()
    api_key = os.environ["TWILIO_API_KEY"].strip()
    api_secret = os.environ["TWILIO_API_SECRET"].strip()
    twiml_app_sid = os.environ["TWILIO_TWIML_APP_SID"].strip()
    client_identity = identity or status["client_identity"]

    token = AccessToken(account_sid, api_key, api_secret, identity=client_identity, ttl=3600)
    token.add_grant(VoiceGrant(outgoing_application_sid=twiml_app_sid, incoming_allow=True))

    raw_jwt = token.to_jwt()
    if isinstance(raw_jwt, bytes):
        raw_jwt = raw_jwt.decode("utf-8")

    return {
        "token": raw_jwt,
        "identity": client_identity,
        "business_number": status["business_number"],
    }, None


def build_incoming_call_twiml(client_identity: str, dial_status_url: str, ring_timeout: int = 25) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        '<Say language="en-IN">Welcome to Dharti Agri Rentals. Connecting your call to an executive.</Say>'
        f'<Dial timeout="{int(ring_timeout)}" action="{_xml_escape(dial_status_url)}" method="POST">'
        f"<Client>{_xml_escape(client_identity)}</Client>"
        "</Dial>"
        '<Say language="en-IN">Sorry, all executives are busy right now. Please call back shortly.</Say>'
        "</Response>"
    )


def build_reject_twiml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        '<Say language="en-IN">Thank you for calling Dharti Agri Rentals. Please try again shortly.</Say>'
        "<Hangup/>"
        "</Response>"
    )


def end_twilio_call(call_sid: str) -> tuple[bool, str]:
    account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    if not account_sid or not auth_token:
        return False, "Twilio credentials not configured."
    if not call_sid:
        return False, "Missing call SID."

    data = urllib.parse.urlencode({"Status": "completed"}).encode("utf-8")
    auth = base64.b64encode(f"{account_sid}:{auth_token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Calls/{urllib.parse.quote(call_sid)}.json",
        data=data,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return True, str(body.get("status", "completed"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        return False, f"Twilio HTTP {exc.code}: {detail[:200]}"
    except Exception as exc:
        return False, str(exc)[:200]


def _xml_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )
