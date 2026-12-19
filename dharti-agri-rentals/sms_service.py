"""Backwards-compatible re-export of services.sms_service."""

from services.sms_service import (  # noqa: F401
    CROP_HINDI_MAP,
    PAYMENT_HINDI_MAP,
    UNIT_HINDI_MAP,
    build_booking_confirmation_hindi,
    build_payment_receipt_hindi,
    build_payment_reminder_hindi,
    contains_malayalam,
    detect_source_language,
    dispatch_hindi_sms,
    extract_hindi_booking_params,
    get_sms_gateway_status,
    malayalam_to_hindi_text,
    normalize_indian_phone,
    send_booking_sms,
)
