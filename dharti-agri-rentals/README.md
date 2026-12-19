# Dharti Agri Rentals — Farm Machinery Rental Management System

A full-stack web application built for **Dharti Agri Rentals** (Indore, MP), serving ~1,200 small farmers across **40 villages** growing **Soybean (Kharif/Monsoon)** and **Wheat (Rabi/Winter)**.

## Stack
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (zero external CDN or JS framework dependencies)
- **Backend:** Python Flask (`3.x`)
- **Database:** SQLite (relational schema with foreign keys, indexes, WAL mode, and atomic `BEGIN IMMEDIATE` booking transactions)

## Fleet & Services
| Service | Rate | Includes |
| --- | --- | --- |
| **Tractor + Rotavator** (`8` tractors) | ₹1,000 / hour | Tractor, rotavator, operator & diesel |
| **Seed Drill** (`5` seed drills) | ₹900 / acre | Straight-row sowing, pulled by our tractor + operator |
| **Combine Harvester** (`2` combines) | ₹2,000 / acre | Cuts, threshes & cleans crop in one pass + operator |
| **Small Tools** (`8` battery sprayers, `4` water pumps) | ₹300 / day | Take-home against refundable deposit (₹500 sprayer / ₹1,000 pump) |
| **Straw Reaper** (`2` straw reapers) | ₹700 / acre | Pulled by our tractor + operator |

All **10 operators** are scheduled alongside machines. For every booking requiring an operator (and a coupled tractor for Seed Drill / Straw Reaper), the booking engine validates availability atomically so no machine, tractor, or operator can ever be double-booked.

## Sample Login Credentials
| Role | Phone / Username | Password |
| --- | --- | --- |
| **Admin** (Full access) | `admin` (or `9826000001`) | `admin123` |
| **Owner** (Business reports & dues) | `owner` (or `9826000002`) | `owner123` |
| **Customer** (Sample farmer — Ramesh Patel) | `9826111001` | `farmer123` |

New farmers can create an account directly from `/login#signup` using their 10-digit mobile number, village (from 40 Indore villages), and password.

## Run Locally
```bash
cd dharti-agri-rentals
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
Then open `http://127.0.0.1:5050`.

The SQLite database is automatically created and seeded at `instance/dharti_agri.db` on first startup.

## Automatic Simple Hindi SMS Notifications
Every confirmed booking automatically triggers a simple Hindi confirmation SMS (plus payment receipts and payment reminders).

- **Default (Demo / Simulator mode):** Outgoing Hindi messages are stored in the `sms_messages` SQL table with status `sent` and displayed immediately in the booking confirmation popup, the Customer Hindi SMS Inbox, and the Admin Hindi SMS Log.
- **Live Carrier SMS (Optional):** Set environment variables from `.env.example` to dispatch real SMS to farmers' phones with zero code changes:
  - **Fast2SMS (India):** `FAST2SMS_API_KEY`
  - **Twilio:** `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`

## Key Features
- **Public Live Availability Board (`/availability`):** Day timeline grid showing every machine's booked/free hours and how many of the 10 operators are free each hour (without leaking private phone numbers).
- **Customer Portal (`/customer`):** Full booking form (name, phone, village, crop, acres, machine, time slot, notes), live availability check & bill estimate, **UPI** (with QR & reference) and **COD** payment methods, automatic Hindi SMS preview, consolidated farmer bill, and payment reminder banner until balance is zero.
- **Printable Consolidated Bill (`/bill/<customer_id>`):** One clear bill per farmer listing every job, crop, acres, hours, days, rate, deposit, paid amount, due balance, payment history, and active Hindi reminder.
- **Admin Console (`/admin`):** Full management of bookings (status, operator reassignment, actual qty updates), fleet & tools, all 10 operators & schedules, running costs per machine (diesel, repairs, wages, oil/filter), farmers & one-click Hindi payment reminders (individual or bulk), 40 villages directory, and Hindi SMS log.
- **Owner Dashboard (`/owner`):** Today / This Week / This Season business view with income & running cost per machine, pure-SVG charts, utilization %, money owed by village, WhatsApp-ready English & Hindi summary sharing, CSV export, and print/PDF support.
