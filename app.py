
from flask import Flask, render_template, request, jsonify
from database import init_db, get_db
from datetime import datetime

app = Flask(__name__)

init_db()


app = Flask(__name__)

init_db()

@app.route("/")
def executive():
    return render_template("executive.html")


@app.route("/api/stats")
def stats():
    db = get_db()

    total_calls = db.execute(
        "SELECT COUNT(*) FROM calls"
    ).fetchone()[0]

    missed_calls = db.execute(
        "SELECT COUNT(*) FROM calls WHERE status='Missed'"
    ).fetchone()[0]

    total_bookings = db.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0]

    return jsonify({
        "total_calls": total_calls,
        "missed_calls": missed_calls,
        "total_bookings": total_bookings
    })


@app.route("/api/bookings", methods=["GET", "POST"])
def bookings():

    db = get_db()

    if request.method == "POST":

        data = request.get_json()

        if not all(data.get(field) for field in [
            "name", "phone", "village",
            "equipment", "acres", "date"
        ]):
            return jsonify({"error": "Missing required fields"}), 400

        cursor = db.execute("""
            INSERT INTO bookings
            (name, phone, village, equipment, acres, date, notes, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data["name"],
            data["phone"],
            data["village"],
            data["equipment"],
            data["acres"],
            data["date"],
            data.get("notes", ""),
            "Pending",
            datetime.now().isoformat()
        ))

        db.commit()

        return jsonify({
            "message": "Booking saved successfully",
            "booking_id": cursor.lastrowid
        }), 201

    records = db.execute(
        "SELECT * FROM bookings ORDER BY id DESC"
    ).fetchall()

    return jsonify([dict(row) for row in records])


@app.route("/api/calls", methods=["GET", "POST"])
def calls():

    db = get_db()

    if request.method == "POST":

        data = request.get_json()

        cursor = db.execute("""
            INSERT INTO calls
            (phone, name, status, created_at)
            VALUES (?, ?, ?, ?)
        """, (
            data.get("phone", ""),
            data.get("name", "Unknown Farmer"),
            data.get("status", "Missed"),
            datetime.now().isoformat()
        ))

        db.commit()

        return jsonify({
            "message": "Call record saved",
            "call_id": cursor.lastrowid
        }), 201

    records = db.execute(
        "SELECT * FROM calls ORDER BY id DESC"
    ).fetchall()

    return jsonify([dict(row) for row in records])


if __name__ == "__main__":
    app.run(debug=True)
