# Event & Ticket Booking Platform

Python, Flask and MySQL based Event and Ticket Booking System.

## Features
- User registration and login (passwords stored hashed)
- Browse and search upcoming events
- Book tickets (seat count is checked, so no overbooking)
- View and cancel your bookings (seats are released)
- Admin panel to add and delete events (first registered user becomes admin)

## Setup
1. Install MySQL and run `schema.sql` (creates database `event_booking`, tables and 3 sample events).
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and put your MySQL password in it.
4. `python app.py` and open http://127.0.0.1:5000

## Project structure
```
app.py            Flask routes and database code
schema.sql        MySQL tables and sample data
templates/        HTML pages (Jinja2)
static/style.css  Styling
```
