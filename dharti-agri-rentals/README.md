# Dharti Agri Rentals — Unified Farm Machinery & Call Center Platform

A single, full-stack Flask web application for **Dharti Agri Rentals** (Indore, MP), combining the main agricultural equipment rental platform with an integrated **Call Center Console** sharing ONE backend, ONE authentication system, and ONE SQLite database.

## Stack
- **Frontend:** HTML5, CSS3 (matching Light & Dark themes + EN/हिंदी language toggle), Vanilla JavaScript
- **Backend:** Python Flask (`3.x`) with session-based Role-Based Access Control (RBAC)
- **Database:** SQLite (`instance/dharti_agri.db`) with foreign keys, WAL mode, safe idempotent migrations, and atomic `BEGIN IMMEDIATE` booking transactions
- **Telephony & SMS:** Twilio Voice WebRTC browser calling + signed webhooks, Fast2SMS (India DLT-ready) or Twilio SMS, Malayalam → Hindi Devanagari conversion

## Project Structure (`dharti-agri-rentals/`)
```text
dharti-agri-rentals/
├── app.py                  # Unified Flask server, RBAC, all APIs & signed Twilio webhooks
├── database.py             # Shared SQLite schema + safe non-destructive migrations
├── booking_engine.py       # Atomic availability & pricing engine (shared by web & call center)
├── seed_data.py            # Idempotent sample data + default Executive account
├── sms_service.py          # Hindi SMS builder, Malayalam->Hindi converter & gateway dispatcher
├── telephony_service.py    # Twilio Voice AccessToken, TwiML, hangup & HMAC signature check
├── requirements.txt        # flask, werkzeug, python-dotenv, twilio
├── .env.example            # Template for secrets (copy to .env — never commit .env!)
├── instance/
│   └── dharti_agri.db      # Single shared database (auto-migrated safely)
├── templates/
│   ├── base.html           # Shared navbar (includes Call Center for Executive/Admin)
│   ├── index.html          # Main landing page
│   ├── login.html          # Shared login (Customer, Executive, Admin, Owner)
│   ├── availability.html   # Live schedule board
│   ├── customer.html       # Farmer booking & bills portal
│   ├── admin.html          # Admin management console
│   ├── owner.html          # Owner analytics & dues dashboard
│   ├── bill.html           # Printable consolidated farmer bill
│   └── callcenter.html     # Integrated Call Center Console (matching GUI + FIFO queue panel)
└── static/
    ├── css/
    │   ├── styles.css      # Shared design system (light & dark variables)
    │   └── callcenter.css  # Call Center layout & sticky FIFO call queue styles
    └── js/
        ├── api.js, i18n.js, availability.js, customer.js, admin.js, owner.js
        └── callcenter.js   # Call Center real-time queue, lookup, booking & Hindi SMS UI
```

## Login Credentials & URLs
- **General Login:** `http://127.0.0.1:5001/login`
- **Executive Login:** `http://127.0.0.1:5001/executive/login` (or the **Executive Login** tab on `/login`)
- **Executive Call Center Dashboard:** `http://127.0.0.1:5001/callcenter`

| Role | Email / Username / Phone | Password | Landing Page |
| --- | --- | --- | --- |
| **Admin** (Full access + Call Center) | `admin` (or `9826000001`) | `admin123` | `/admin` |
| **Owner** (Business reports & dues) | `owner` (or `9826000002`) | `owner123` | `/owner` |
| **Executive** (Call Center Console) | `executive@dharti.in` / `executive` / `9826000003` | `exec123` *(or `EXECUTIVE_PASSWORD` in `.env`)* | `/callcenter` |
| **Customer** (Sample farmer — Ramesh Patel) | `9826111001` | `farmer123` | `/customer` |

*(Administrators can also create additional Executive accounts from **Admin Console → + New Executive**.)*

## Run Locally (Single Server)
```powershell
cd "d:\PROJECTS\DhartiFlow\dharti-agri-rentals"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # optional: add Twilio / Fast2SMS keys
python app.py
```
Then open **`http://127.0.0.1:5001`**.

## Integrated Modules
- **Home (`/`) & Login (`/login`)** — Shared login, signup, EN/हिंदी toggle, Light/Dark theme.
- **Live Schedule (`/availability`)** — Real-time machine, coupled tractor, and operator availability.
- **Customer Portal (`/customer`) & Printable Bill (`/bill/<id>`)** — Self-service booking, UPI/COD, Hindi SMS inbox.
- **Admin Console (`/admin`)** — Full management of bookings (including Call Center bookings), fleet, 10 operators, expenses, farmers & dues, 40 villages, and SMS log.
- **Owner Dashboard (`/owner`)** — Income, running cost, profit, utilization, and village dues analytics.
- **Call Center (`/callcenter`)** — Available to **Executive** and **Admin**:
  - Sticky right-side **Incoming Calls FIFO Queue** (`1st`, `2nd`, `3rd`, Accept, Reject, Active Call Card with Mute & End Call, Callback button for missed/rejected calls).
  - Real Twilio Voice WebRTC calling when configured (plus clearly-tagged `DEMO` call button for testing without credentials).
  - Shared **Farmer Lookup & Registration** directly into the `users` table.
  - **Equipment Booking** reusing the exact `booking_engine.py` availability & pricing logic, saving directly to `bookings` (`source='callcenter'`).
  - **Malayalam → Hindi SMS Confirmation** preview, edit, approve & send into the shared `sms_messages` table with honest status reporting (`not_sent` when no gateway credentials are configured).
  - Searchable **Call History** linked to farmers and bookings.

## Enabling Real Twilio Calls & Live Hindi SMS
1. Copy `.env.example` to `.env` inside `dharti-agri-rentals/` and never commit `.env`.
2. **Twilio Voice:** Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `TWILIO_API_KEY`, `TWILIO_API_SECRET`, `TWILIO_TWIML_APP_SID`, and `PUBLIC_BASE_URL` (HTTPS ngrok URL for local testing).
3. Configure your Twilio phone number's **Voice → A call comes in** webhook to `POST <PUBLIC_BASE_URL>/webhooks/twilio/voice`.
4. **Live Hindi SMS:** Set either `FAST2SMS_API_KEY` (+ optional `FAST2SMS_SENDER_ID`, `FAST2SMS_DLT_TEMPLATE_ID` for India DLT compliance) or Twilio SMS variables.
