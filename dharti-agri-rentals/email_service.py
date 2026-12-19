"""Email (SMTP / simulated) bill sender adapted from Terminal Based/notifications.py."""

import os
import smtplib
import ssl
from email.message import EmailMessage

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")
FALLBACK_ENV_PATH = os.path.join(os.path.dirname(BASE_DIR), "Terminal Based", ".env")


def _load_env_file(path: str) -> dict:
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


def _get_setting(key: str, env_values: dict, default: str = "") -> str:
    env_val = os.environ.get(key)
    if env_val is not None and env_val.strip() != "":
        return env_val.strip()
    return env_values.get(key, default).strip()


def build_bill_email_body(bill: dict) -> tuple[str, str]:
    """Format a clean plain-text bill email subject and body."""
    cust = bill["customer"]
    s = bill["summary"]
    subject = f"Dharti Agri Rentals — Your Bill Statement (Balance Due: ₹{s['balance_due']:,.0f})"

    lines = [
        "Dharti Agri Rentals — Indore",
        "==========================================",
        f"Billed To : {cust['name']}",
        f"Phone     : {cust['phone']}",
        f"Village   : {cust.get('village_name') or '—'}",
        f"Generated : {bill['generated_at']}",
        "",
        "JOBS & RENTALS:",
        "------------------------------------------",
    ]
    for it in bill["items"]:
        lines.append(
            f"- {it['booking_code']} | {it['booking_date']} | {it['service_name_en']} ({it['unit_code']})"
        )
        lines.append(
            f"  Days: {it['days_logged'] or 0} | Hrs: {it['hours_logged'] or 0} | "
            f"Bill Amt: ₹{it['subtotal']:,.0f} + Deposit: ₹{it['deposit_amount']:,.0f} = "
            f"Total: ₹{it['total_amount']:,.0f} | Paid: ₹{it['paid_amount']:,.0f} | Due: ₹{it['due_amount']:,.0f}"
        )

    lines.extend([
        "",
        "SUMMARY:",
        "------------------------------------------",
        f"Total Jobs                   : {s['job_count']}",
        f"Bill Amount (Rental)         : ₹{s['total_subtotal']:,.0f}",
        f"Deposit Added                : ₹{s['total_deposit']:,.0f}",
        f"Total Bill Amount (incl. Dep): ₹{s['total_billed']:,.0f}",
        f"Total Paid                   : ₹{s['total_paid']:,.0f}",
        f"Balance Due                  : ₹{s['balance_due']:,.0f}",
        "",
        f"UPI ID for payment: {bill['upi_id']}",
        "Thank you for choosing Dharti Agri Rentals!",
    ])
    return subject, "\n".join(lines)


def send_bill_email(recipient_email: str, subject: str, body: str) -> dict:
    """Send bill email via SMTP configured in .env, or simulate if SMTP is not set."""
    env_values = _load_env_file(FALLBACK_ENV_PATH)
    env_values.update(_load_env_file(ENV_PATH))

    smtp_host = _get_setting("SMTP_HOST", env_values)
    smtp_port_raw = _get_setting("SMTP_PORT", env_values, "587")
    smtp_user = _get_setting("SMTP_USER", env_values)
    smtp_password = _get_setting("SMTP_PASSWORD", env_values)
    smtp_from = _get_setting("SMTP_FROM", env_values, smtp_user or "noreply@dhartiagri.local")

    status = "SIMULATED"
    error_note = ""

    if smtp_host and smtp_user and smtp_password:
        try:
            smtp_port = int(smtp_port_raw)
            if "gmail.com" in smtp_host.lower():
                smtp_password = smtp_password.replace(" ", "")

            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = smtp_from
            msg["To"] = recipient_email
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

    return {
        "status": status,
        "recipient": recipient_email,
        "subject": subject,
        "error": error_note,
    }
