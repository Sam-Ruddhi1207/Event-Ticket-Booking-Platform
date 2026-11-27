"""EventBook - hosted version (SQLite). Same website as the MySQL version,
but the data is stored in a small file (event_booking.db), so it can run on
free hosting such as PythonAnywhere without a MySQL server."""
import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (Flask, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "event_booking.db")

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key-2026")

# Read DATETIME columns back as Python datetime objects
sqlite3.register_converter(
    "DATETIME", lambda b: datetime.strptime(b.decode(), "%Y-%m-%d %H:%M:%S"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT,
    venue TEXT NOT NULL,
    event_date DATETIME NOT NULL,
    price REAL NOT NULL,
    total_seats INTEGER NOT NULL,
    available_seats INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    event_id INTEGER NOT NULL REFERENCES events(id),
    tickets INTEGER NOT NULL,
    total_amount REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'CONFIRMED',
    booked_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SAMPLE_EVENTS = [
    ("Tech Fest 2026", "Coding contest, workshops and project expo.", "DY Patil Auditorium, Kolhapur", "2026-12-20 10:00:00", 199, 200),
    ("Classical Music Night", "An evening of live classical music.", "Keshavrao Bhosale Theatre, Kolhapur", "2026-12-28 19:00:00", 350, 150),
    ("Stand-up Comedy Show", "Top comedians, one night.", "City Hall, Kolhapur", "2027-01-05 20:00:00", 500, 100),
    ("Startup Pitch Day", "Student founders pitch their ideas to local investors.", "DY Patil Auditorium, Kolhapur", "2026-12-12 11:00:00", 100, 250),
    ("Winter Food Festival", "Street food, live cooking and dessert stalls.", "Rajarampuri Ground, Kolhapur", "2026-12-18 17:00:00", 150, 500),
    ("Dance Night", "Live DJ, dance floor and light show.", "Hotel Sayaji, Kolhapur", "2027-01-15 20:00:00", 400, 120),
    ("Python and AI Workshop", "Hands-on workshop on Python, Flask and AI tools.", "Computer Lab, DY Patil University", "2027-01-22 10:00:00", 250, 60),
    ("Marathi Natak: Premache Rang", "A popular Marathi stage play.", "Keshavrao Bhosale Theatre, Kolhapur", "2027-01-30 18:30:00", 300, 180),
    ("Photography Walk", "Guided photo walk around Panhala Fort.", "Panhala Fort, Kolhapur", "2027-02-07 07:00:00", 120, 40),
    ("Cricket Fan Night", "Big-screen match screening with food and games.", "Shahu Stadium, Kolhapur", "2027-02-14 19:00:00", 200, 300),
    ("Kolhapur Marathon 2027", "5 km, 10 km and 21 km runs for all ages.", "Rankala Lake, Kolhapur", "2027-03-01 06:00:00", 350, 400),
]


def init_db():
    """Create the tables and add sample events the first time the app starts."""
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    if con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0:
        con.executemany(
            "INSERT INTO events (title, description, venue, event_date, price, "
            "total_seats, available_seats) VALUES (?,?,?,?,?,?,?)",
            [(t, d, v, when, p, s, s) for (t, d, v, when, p, s) in SAMPLE_EVENTS])
    con.commit()
    con.close()


init_db()


# ---------- Database helpers ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, params=(), one=False):
    rows = [dict(r) for r in get_db().execute(sql, params).fetchall()]
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    db = get_db()
    cur = db.execute(sql, params)
    db.commit()
    return cur.lastrowid, cur.rowcount


# ---------- Login helpers ----------
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "error")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            flash("Admin access only.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


# ---------- Public pages ----------
@app.route("/")
def index():
    search = request.args.get("q", "").strip()
    if search:
        events = query(
            "SELECT * FROM events WHERE event_date >= datetime('now','localtime') "
            "AND (title LIKE ? OR venue LIKE ?) ORDER BY event_date",
            (f"%{search}%", f"%{search}%"))
    else:
        events = query(
            "SELECT * FROM events WHERE event_date >= datetime('now','localtime') "
            "ORDER BY event_date")
    return render_template("index.html", events=events, search=search)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        if not name or not email or len(password) < 6:
            flash("Fill all fields. Password needs at least 6 characters.", "error")
            return render_template("register.html")
        if query("SELECT id FROM users WHERE email=?", (email,), one=True):
            flash("This email is already registered.", "error")
            return render_template("register.html")
        # The very first user to register becomes the admin
        is_first = query("SELECT COUNT(*) AS c FROM users", one=True)["c"] == 0
        execute(
            "INSERT INTO users (name, email, password_hash, is_admin) VALUES (?,?,?,?)",
            (name, email, generate_password_hash(password), 1 if is_first else 0))
        flash("Registration successful. Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        user = query("SELECT * FROM users WHERE email=?", (email,), one=True)
        if user and check_password_hash(user["password_hash"], request.form["password"]):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["is_admin"] = bool(user["is_admin"])
            flash(f"Welcome, {user['name']}!", "success")
            nxt = request.args.get("next")
            return redirect(nxt if nxt and nxt.startswith("/") else url_for("index"))
        flash("Wrong email or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


# ---------- Booking ----------
@app.route("/event/<int:event_id>", methods=["GET", "POST"])
def event_detail(event_id):
    event = query("SELECT * FROM events WHERE id=?", (event_id,), one=True)
    if not event:
        flash("Event not found.", "error")
        return redirect(url_for("index"))

    if request.method == "POST":
        if "user_id" not in session:
            flash("Please log in to book tickets.", "error")
            return redirect(url_for("login", next=request.path))
        try:
            tickets = int(request.form["tickets"])
        except ValueError:
            tickets = 0
        if tickets < 1 or tickets > 10:
            flash("You can book 1 to 10 tickets at a time.", "error")
            return redirect(url_for("event_detail", event_id=event_id))

        # Reduce seats only if enough are left (prevents overbooking)
        _, changed = execute(
            "UPDATE events SET available_seats = available_seats - ? "
            "WHERE id=? AND available_seats >= ?",
            (tickets, event_id, tickets))
        if changed == 0:
            flash("Sorry, not enough seats available.", "error")
            return redirect(url_for("event_detail", event_id=event_id))

        total = float(event["price"]) * tickets
        execute(
            "INSERT INTO bookings (user_id, event_id, tickets, total_amount) "
            "VALUES (?,?,?,?)", (session["user_id"], event_id, tickets, total))
        flash(f"Booked {tickets} ticket(s). Total Rs. {total:.2f}", "success")
        return redirect(url_for("my_bookings"))

    return render_template("event_detail.html", event=event)


@app.route("/my-bookings")
@login_required
def my_bookings():
    bookings = query(
        "SELECT b.*, e.title, e.venue, e.event_date FROM bookings b "
        "JOIN events e ON e.id = b.event_id WHERE b.user_id=? "
        "ORDER BY b.id DESC", (session["user_id"],))
    return render_template("my_bookings.html", bookings=bookings)


@app.route("/cancel/<int:booking_id>", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    b = query("SELECT * FROM bookings WHERE id=? AND user_id=?",
              (booking_id, session["user_id"]), one=True)
    if not b or b["status"] != "CONFIRMED":
        flash("Booking not found or already cancelled.", "error")
    else:
        execute("UPDATE bookings SET status='CANCELLED' WHERE id=?", (booking_id,))
        execute("UPDATE events SET available_seats = available_seats + ? WHERE id=?",
                (b["tickets"], b["event_id"]))
        flash("Booking cancelled. Seats released.", "success")
    return redirect(url_for("my_bookings"))


# ---------- Admin ----------
@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    if request.method == "POST":
        try:
            seats = int(request.form["seats"])
            price = float(request.form["price"])
            when = datetime.strptime(request.form["event_date"], "%Y-%m-%dT%H:%M")
        except ValueError:
            flash("Please enter valid price, seats and date.", "error")
            return redirect(url_for("admin"))
        execute(
            "INSERT INTO events (title, description, venue, event_date, price, "
            "total_seats, available_seats) VALUES (?,?,?,?,?,?,?)",
            (request.form["title"].strip(), request.form["description"].strip(),
             request.form["venue"].strip(), when.strftime("%Y-%m-%d %H:%M:%S"),
             price, seats, seats))
        flash("Event added.", "success")
        return redirect(url_for("admin"))
    events = query("SELECT * FROM events ORDER BY event_date")
    return render_template("admin.html", events=events)


@app.route("/admin/delete/<int:event_id>", methods=["POST"])
@admin_required
def delete_event(event_id):
    if query("SELECT id FROM bookings WHERE event_id=? LIMIT 1", (event_id,), one=True):
        flash("Cannot delete: this event already has bookings.", "error")
    else:
        execute("DELETE FROM events WHERE id=?", (event_id,))
        flash("Event deleted.", "success")
    return redirect(url_for("admin"))


if __name__ == "__main__":
    app.run(debug=True)
