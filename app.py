import os
from datetime import datetime
from functools import wraps

import mysql.connector
from dotenv import load_dotenv
from flask import (Flask, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")


# ---------- Database helpers ----------
def get_db():
    if "db" not in g:
        g.db = mysql.connector.connect(
            host=os.getenv("DB_HOST", "localhost"),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD", ""),
            database=os.getenv("DB_NAME", "event_booking"),
        )
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, params=(), one=False):
    cur = get_db().cursor(dictionary=True)
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    db = get_db()
    cur = db.cursor()
    cur.execute(sql, params)
    db.commit()
    last_id, count = cur.lastrowid, cur.rowcount
    cur.close()
    return last_id, count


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
            "SELECT * FROM events WHERE event_date >= NOW() AND "
            "(title LIKE %s OR venue LIKE %s) ORDER BY event_date",
            (f"%{search}%", f"%{search}%"))
    else:
        events = query(
            "SELECT * FROM events WHERE event_date >= NOW() ORDER BY event_date")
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
        if query("SELECT id FROM users WHERE email=%s", (email,), one=True):
            flash("This email is already registered.", "error")
            return render_template("register.html")
        # The very first user to register becomes the admin
        is_first = query("SELECT COUNT(*) AS c FROM users", one=True)["c"] == 0
        execute(
            "INSERT INTO users (name, email, password_hash, is_admin) "
            "VALUES (%s, %s, %s, %s)",
            (name, email, generate_password_hash(password), 1 if is_first else 0))
        flash("Registration successful. Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        user = query("SELECT * FROM users WHERE email=%s", (email,), one=True)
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
    event = query("SELECT * FROM events WHERE id=%s", (event_id,), one=True)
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
            "UPDATE events SET available_seats = available_seats - %s "
            "WHERE id=%s AND available_seats >= %s",
            (tickets, event_id, tickets))
        if changed == 0:
            flash("Sorry, not enough seats available.", "error")
            return redirect(url_for("event_detail", event_id=event_id))

        total = float(event["price"]) * tickets
        execute(
            "INSERT INTO bookings (user_id, event_id, tickets, total_amount) "
            "VALUES (%s, %s, %s, %s)",
            (session["user_id"], event_id, tickets, total))
        flash(f"Booked {tickets} ticket(s). Total Rs. {total:.2f}", "success")
        return redirect(url_for("my_bookings"))

    return render_template("event_detail.html", event=event)


@app.route("/my-bookings")
@login_required
def my_bookings():
    bookings = query(
        "SELECT b.*, e.title, e.venue, e.event_date FROM bookings b "
        "JOIN events e ON e.id = b.event_id WHERE b.user_id=%s "
        "ORDER BY b.booked_at DESC", (session["user_id"],))
    return render_template("my_bookings.html", bookings=bookings)


@app.route("/cancel/<int:booking_id>", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    b = query("SELECT * FROM bookings WHERE id=%s AND user_id=%s",
              (booking_id, session["user_id"]), one=True)
    if not b or b["status"] != "CONFIRMED":
        flash("Booking not found or already cancelled.", "error")
    else:
        execute("UPDATE bookings SET status='CANCELLED' WHERE id=%s", (booking_id,))
        execute("UPDATE events SET available_seats = available_seats + %s WHERE id=%s",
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
            "total_seats, available_seats) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (request.form["title"].strip(), request.form["description"].strip(),
             request.form["venue"].strip(), when, price, seats, seats))
        flash("Event added.", "success")
        return redirect(url_for("admin"))
    events = query("SELECT * FROM events ORDER BY event_date")
    return render_template("admin.html", events=events)


@app.route("/admin/delete/<int:event_id>", methods=["POST"])
@admin_required
def delete_event(event_id):
    if query("SELECT id FROM bookings WHERE event_id=%s LIMIT 1", (event_id,), one=True):
        flash("Cannot delete: this event already has bookings.", "error")
    else:
        execute("DELETE FROM events WHERE id=%s", (event_id,))
        flash("Event deleted.", "success")
    return redirect(url_for("admin"))


if __name__ == "__main__":
    app.run(debug=True)
