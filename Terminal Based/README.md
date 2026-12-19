# Agricultural Equipment Rental System

A simple, menu-driven, terminal-based Agricultural Equipment Rental System built with **Python 3** and **SQLite** using only the Python standard library (no external packages required).

## Features

- **User Registration & Login**: Register with name, 10-digit mobile number, email, address, and password. Log in with mobile number and password. Passwords are securely hashed with PBKDF2-HMAC-SHA256 and a unique random salt.
- **Pre-loaded Equipment Inventory** (auto-seeded on first launch):
  - 10 Tractors (Rs. 1500/day)
  - 10 Lawn Mowers (Rs. 400/day)
  - 5 Seed Drills (Rs. 800/day)
  - 2 Combine Harvesters (Rs. 4500/day)
  - 2 Straw Reapers (Rs. 2200/day)
  - 5 Rotavators (Rs. 1000/day)
- **Browse Equipment**: View all machines, filter available machines only, or filter by category.
- **Rent Equipment**: Select an available machine, choose a booking date (`YYYY-MM-DD`) and duration (1–30 days), review the calculated cost, and confirm. Atomic SQLite transactions prevent double booking.
- **Notifications**:
  - Sends a confirmation email via SMTP when credentials are configured.
  - Automatically simulates the email in the terminal if SMTP credentials are not set.
  - Generates and displays a mock Hindi SMS with the farmer's mobile number.
  - Logs all email and SMS notifications in SQLite.
- **My Rentals & Return Equipment**: View current (`Active`) and previous (`Returned`) bookings with booking ID, equipment, date, duration, cost, and status. Return active rentals directly from **My Rentals** to make the equipment available again.
- **My Profile**: View user details and booking counts.

## Project Structure

```text
Agri/
├── main.py           # Entry point, Welcome Menu, and Main Menu
├── database.py       # SQLite connection, schema creation, and initial seeding
├── auth.py           # Registration, login, password hashing, and profile view
├── equipment.py      # Equipment browsing, filtering, and availability lookups
├── bookings.py       # Renting, double-booking prevention, rentals list, and returns
├── notifications.py  # SMTP/simulated email, mock Hindi SMS, and DB logging
├── .env.example      # Sample SMTP configuration template (copy to .env)
├── .gitignore        # Keeps .env and local database out of Git
└── README.md         # Setup and usage instructions
```

When you run the application for the first time, it automatically creates `agri_rental.db` in the project directory with four tables:
- `users`
- `equipment`
- `bookings`
- `notifications`

## Setup & Run

### Prerequisites
- Python 3.8 or higher (no `pip install` needed)

### Run the Application

```bash
cd /path/to/Agri
python3 main.py
```

The database (`agri_rental.db`) is created and populated automatically on first launch.

## Optional: Real Email Notifications via SMTP

If you do not set SMTP environment variables, the app automatically **simulates** email notifications in the terminal and saves them to the `notifications` table with status `SIMULATED`.

To send real emails via SMTP, create a `.env` file in the project folder (you can copy `.env.example`):

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

```env
SMTP_HOST="smtp.gmail.com"
SMTP_PORT="587"
SMTP_USER="your-email@gmail.com"
SMTP_PASSWORD="your-app-password"
SMTP_FROM="your-email@gmail.com"   # optional, defaults to SMTP_USER
```

Then just run:

```bash
python3 main.py
```

Alternatively, you can still set them as shell environment variables (`export SMTP_HOST=...`), which take priority over `.env`.

> **Note:** For Gmail, use an **App Password** instead of your regular account password. Port `465` uses SSL automatically; other ports (like `587`) use STARTTLS. The `.env` file is listed in `.gitignore` so your password stays local.

## Sample Demo Flow

1. Run `python3 main.py`
2. Select **1. Register** and enter your details (e.g., mobile `9876543210`).
3. Select **2. Login** with your mobile number and password.
4. Select **1. Browse Equipment** to see the 34 pre-loaded machines.
5. Select **2. Rent Equipment**, pick a Tractor (e.g., ID `1`), enter a booking date and duration, and confirm (`y`).
6. Check the terminal output for both the **Email Notification** (simulated or real) and the **Mock Hindi SMS**.
7. Select **3. My Rentals** to view your active booking.
8. Choose **1. Return Equipment**, enter the Booking ID, and confirm (`y`) to return the tractor and make it available again.
9. Choose **2. Back to Main Menu**, then **5. Logout**.

## Resetting the Database

To start fresh with the initial 34 machines and no users or bookings, simply delete `agri_rental.db` and run `python3 main.py` again.
