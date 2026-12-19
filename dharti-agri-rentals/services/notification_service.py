"""Dual SMS + WhatsApp notification coordinator for Dharti Agri Rentals.

- Sends SMS and WhatsApp independently after a booking is saved.
- Respects per-channel farmer consent (sms_consent, whatsapp_consent).
- Prevents duplicate sends for the same (booking_id, channel).
- Supports safe retries only for failed / not_sent notifications.
- Never rolls back or cancels a booking if notifications fail.
"""

import os

from services.sms_service import (
    build_booking_confirmation_hindi,
    detect_source_language,
    extract_hindi_booking_params,
    send_booking_sms,
)
from services.whatsapp_service import (
    build_whatsapp_confirmation_hindi,
    send_booking_whatsapp,
)


NON_RETRYABLE_STATUSES = {"sent", "delivered", "read", "queued"}


def _fetch_booking_for_notification(conn, booking_id: int) -> dict | None:
    row = conn.execute(
        """
        SELECT b.*,
               v.name AS village_name,
               st.name_en AS service_name_en,
               st.name_hi AS service_name_hi
        FROM bookings b
        JOIN villages v ON v.id = b.village_id
        JOIN service_types st ON st.id = b.service_type_id
        WHERE b.id = ?
        """,
        (booking_id,),
    ).fetchone()
    return dict(row) if row else None


def _upsert_notification_row(
    conn,
    *,
    booking_id: int,
    farmer_id: int | None,
    phone: str,
    channel: str,
    message_hindi: str,
    template_name: str,
    provider: str,
    provider_message_id: str,
    submission_status: str,
    delivery_status: str,
    error_details: str,
    is_demo: int,
) -> dict:
    existing = conn.execute(
        "SELECT id FROM notifications WHERE booking_id = ? AND channel = ?",
        (booking_id, channel),
    ).fetchone()

    if existing:
        conn.execute(
            """
            UPDATE notifications
            SET farmer_id = ?,
                phone = ?,
                message_hindi = ?,
                template_name = ?,
                provider = ?,
                provider_message_id = ?,
                submission_status = ?,
                delivery_status = ?,
                error_details = ?,
                is_demo = ?,
                updated_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (
                farmer_id, phone, message_hindi, template_name,
                provider, provider_message_id, submission_status,
                delivery_status, error_details, is_demo, existing["id"],
            ),
        )
        nid = existing["id"]
    else:
        cur = conn.execute(
            """
            INSERT INTO notifications (
                booking_id, farmer_id, phone, channel, message_hindi,
                template_name, provider, provider_message_id,
                submission_status, delivery_status, error_details, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                booking_id, farmer_id, phone, channel, message_hindi,
                template_name, provider, provider_message_id,
                submission_status, delivery_status, error_details, is_demo,
            ),
        )
        nid = cur.lastrowid

    return dict(conn.execute("SELECT * FROM notifications WHERE id = ?", (nid,)).fetchone())


def _mirror_sms_to_legacy_table(conn, booking: dict, notif: dict) -> None:
    """Keep existing sms_messages table in sync so Admin/Customer SMS logs work seamlessly."""
    legacy_status = notif["delivery_status"]
    if legacy_status == "skipped_no_consent":
        return
    if legacy_status not in ("sent", "queued", "delivered", "undelivered", "failed", "not_sent"):
        legacy_status = "failed"

    existing = conn.execute(
        "SELECT id FROM sms_messages WHERE booking_id = ? AND message_type = 'booking_confirmation'",
        (booking["id"],),
    ).fetchone()

    src_lang = detect_source_language(booking)
    if existing:
        conn.execute(
            """
            UPDATE sms_messages
            SET message_hindi = ?,
                source_language = ?,
                gateway = ?,
                status = ?,
                provider_ref = ?,
                error_message = ?,
                updated_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (
                notif["message_hindi"],
                src_lang,
                notif["provider"],
                legacy_status,
                notif["provider_message_id"],
                notif["error_details"],
                existing["id"],
            ),
        )
    else:
        conn.execute(
            """
            INSERT INTO sms_messages (
                booking_id, recipient_user_id, recipient_phone, recipient_name,
                message_type, message_hindi, source_language, target_language,
                gateway, status, provider_ref, error_message, updated_at
            ) VALUES (?, ?, ?, ?, 'booking_confirmation', ?, ?, 'Hindi', ?, ?, ?, ?, datetime('now', 'localtime'))
            """,
            (
                booking["id"],
                booking["customer_id"],
                booking["farmer_phone"],
                booking["farmer_name"],
                notif["message_hindi"],
                src_lang,
                notif["provider"],
                legacy_status,
                notif["provider_message_id"],
                notif["error_details"],
            ),
        )


def _dispatch_single_channel(
    conn,
    *,
    booking: dict,
    channel: str,
    consent: bool,
    sms_callback_url: str = "",
    force_retry: bool = False,
) -> dict:
    booking_id = booking["id"]
    existing = conn.execute(
        "SELECT * FROM notifications WHERE booking_id = ? AND channel = ?",
        (booking_id, channel),
    ).fetchone()

    # Prevent duplicate notifications for the same booking and channel
    if existing and existing["delivery_status"] in NON_RETRYABLE_STATUSES:
        return dict(existing)

    if existing and not force_retry and existing["delivery_status"] == "skipped_no_consent" and not consent:
        return dict(existing)

    params = extract_hindi_booking_params(booking)
    if channel == "sms":
        message_hindi = build_booking_confirmation_hindi(booking)
        template_name = os.environ.get("FAST2SMS_DLT_TEMPLATE_ID", "").strip()
    else:
        message_hindi = build_whatsapp_confirmation_hindi(booking)
        template_name = os.environ.get("META_WHATSAPP_TEMPLATE_NAME", "dharti_booking_confirmation_hi").strip()

    if not consent:
        row = _upsert_notification_row(
            conn,
            booking_id=booking_id,
            farmer_id=booking["customer_id"],
            phone=booking["farmer_phone"],
            channel=channel,
            message_hindi=message_hindi,
            template_name=template_name,
            provider="none",
            provider_message_id="",
            submission_status="skipped_no_consent",
            delivery_status="skipped_no_consent",
            error_details=f"Farmer has not opted in to {channel.upper()} notifications.",
            is_demo=0,
        )
        return row

    try:
        if channel == "sms":
            result = send_booking_sms(
                phone=booking["farmer_phone"],
                message_hindi=message_hindi,
                template_vars=params,
                status_callback_url=sms_callback_url,
            )
        else:
            result = send_booking_whatsapp(
                phone=booking["farmer_phone"],
                template_params=params,
                template_name=template_name,
            )
    except Exception as exc:
        result = {
            "provider": "unknown",
            "provider_message_id": "",
            "submission_status": "failed",
            "delivery_status": "failed",
            "error_details": f"Unexpected {channel.upper()} error: {str(exc)[:220]}",
            "is_demo": 0,
        }

    row = _upsert_notification_row(
        conn,
        booking_id=booking_id,
        farmer_id=booking["customer_id"],
        phone=booking["farmer_phone"],
        channel=channel,
        message_hindi=message_hindi,
        template_name=template_name,
        provider=result["provider"],
        provider_message_id=result["provider_message_id"],
        submission_status=result["submission_status"],
        delivery_status=result["delivery_status"],
        error_details=result["error_details"],
        is_demo=result["is_demo"],
    )

    if channel == "sms":
        _mirror_sms_to_legacy_table(conn, booking, row)
        if row["delivery_status"] in ("sent", "delivered", "queued"):
            conn.execute(
                "UPDATE bookings SET sms_sent_at = datetime('now', 'localtime') WHERE id = ?",
                (booking_id,),
            )

    return row


def send_booking_notifications(
    conn,
    booking_id: int,
    *,
    sms_consent: bool,
    whatsapp_consent: bool,
    sms_callback_url: str = "",
) -> dict:
    """Coordinate independent SMS and WhatsApp confirmations for a saved booking."""
    booking = _fetch_booking_for_notification(conn, booking_id)
    if not booking:
        raise ValueError(f"Booking {booking_id} not found.")

    sms_row = _dispatch_single_channel(
        conn,
        booking=booking,
        channel="sms",
        consent=bool(sms_consent),
        sms_callback_url=sms_callback_url,
    )
    wa_row = _dispatch_single_channel(
        conn,
        booking=booking,
        channel="whatsapp",
        consent=bool(whatsapp_consent),
        sms_callback_url=sms_callback_url,
    )
    conn.commit()
    return {"sms": sms_row, "whatsapp": wa_row}


def retry_booking_notification(
    conn,
    booking_id: int,
    channel: str,
    *,
    sms_callback_url: str = "",
) -> tuple[dict, bool]:
    """Safely retry a failed / not_sent notification without duplicating sent ones.

    Returns (notification_row, did_attempt).
    """
    if channel not in ("sms", "whatsapp"):
        raise ValueError("Channel must be 'sms' or 'whatsapp'.")

    booking = _fetch_booking_for_notification(conn, booking_id)
    if not booking:
        raise ValueError("Booking not found.")

    existing = conn.execute(
        "SELECT * FROM notifications WHERE booking_id = ? AND channel = ?",
        (booking_id, channel),
    ).fetchone()

    if existing and existing["delivery_status"] in NON_RETRYABLE_STATUSES:
        return dict(existing), False

    consent = bool(booking.get("sms_consent") if channel == "sms" else booking.get("whatsapp_consent"))
    row = _dispatch_single_channel(
        conn,
        booking=booking,
        channel=channel,
        consent=consent,
        sms_callback_url=sms_callback_url,
        force_retry=True,
    )
    conn.commit()
    return row, True


def get_booking_notifications(conn, booking_id: int) -> dict:
    rows = conn.execute(
        "SELECT * FROM notifications WHERE booking_id = ? ORDER BY channel",
        (booking_id,),
    ).fetchall()
    result = {"sms": None, "whatsapp": None}
    for r in rows:
        result[r["channel"]] = dict(r)
    return result
