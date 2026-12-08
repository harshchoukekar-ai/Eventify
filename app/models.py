"""Database model helpers."""

from datetime import date, timedelta

from .database import get_db
from .tickets import create_ticket_code


def create_customer(name, email, password_hash):
    """Create a customer account and return its database id."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO customers (name, email, password_hash) VALUES (?, ?, ?)",
        (name, email, password_hash),
    )
    db.commit()
    return cursor.lastrowid


def get_customer_by_email(email):
    """Return one customer by email, including its password hash."""
    db = get_db()
    return db.execute(
        "SELECT id, name, email, password_hash FROM customers WHERE email = ?",
        (email,),
    ).fetchone()


def get_customer_by_id(customer_id):
    """Return a customer's public profile, or None if absent."""
    if customer_id is None:
        return None
    db = get_db()
    return db.execute(
        "SELECT id, name, email FROM customers WHERE id = ?",
        (customer_id,),
    ).fetchone()


def get_customer_bookings(customer_id):
    """Return bookings that belong to one authenticated customer."""
    db = get_db()
    return db.execute(
        "SELECT bookings.id, bookings.name, bookings.email, bookings.phone, "
        "bookings.ticket_price, bookings.created_at, events.title AS event_name, "
        "events.id AS event_id, events.event_date, events.event_time, events.location, "
        "tickets.id AS ticket_id, tickets.redeemed_at "
        "FROM bookings "
        "JOIN events ON events.id = bookings.event_id "
        "LEFT JOIN tickets ON tickets.booking_id = bookings.id "
        "WHERE bookings.customer_id = ? "
        "ORDER BY bookings.created_at DESC, bookings.id DESC",
        (customer_id,),
    ).fetchall()


def get_customer_ticket(customer_id, booking_id):
    """Return one ticket only when its booking belongs to the customer."""
    db = get_db()
    return db.execute(
        "SELECT tickets.booking_id, tickets.event_id, "
        "tickets.created_at AS ticket_created_at, tickets.redeemed_at, "
        "bookings.name, bookings.email, bookings.phone, bookings.ticket_price, "
        "bookings.created_at AS booked_at, events.title AS event_name, "
        "events.event_date, events.event_time, events.location "
        "FROM tickets "
        "JOIN bookings ON bookings.id = tickets.booking_id "
        "JOIN events ON events.id = tickets.event_id "
        "WHERE bookings.customer_id = ? AND bookings.id = ?",
        (customer_id, booking_id),
    ).fetchone()


def get_events():
    """Return all events from the database."""
    db = get_db()
    return db.execute(
        "SELECT id, title, description, event_date, location, image_url, "
        "price, event_time, created_at "
        "FROM events "
        "ORDER BY event_date ASC"
    ).fetchall()


def get_event(event_id):
    """Return one event by id, or None if it does not exist."""
    db = get_db()
    return db.execute(
        "SELECT id, title, description, event_date, location, image_url, "
        "price, event_time, created_at "
        "FROM events WHERE id = ?",
        (event_id,),
    ).fetchone()


def create_contact_message(full_name, email, subject, message):
    """Save a contact form submission and return its database id."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO contact_messages (full_name, email, subject, message) "
        "VALUES (?, ?, ?, ?)",
        (full_name, email, subject, message),
    )
    db.commit()
    return cursor.lastrowid


def create_event(
    title,
    description,
    event_date,
    location,
    image_url="",
    price=0.0,
    event_time="12:00",
):
    """Insert a new event and return its database id."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO events "
        "(title, description, event_date, location, image_url, price, event_time) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (title, description, event_date, location, image_url, price, event_time),
    )
    db.commit()
    return cursor.lastrowid


def update_event(
    event_id,
    title,
    description,
    event_date,
    location,
    image_url,
    price,
    event_time,
):
    """Update an existing event and its current ticket price."""
    db = get_db()
    db.execute(
        "UPDATE events SET title = ?, description = ?, event_date = ?, "
        "location = ?, image_url = ?, price = ?, event_time = ? WHERE id = ?",
        (
            title,
            description,
            event_date,
            location,
            image_url,
            price,
            event_time,
            event_id,
        ),
    )
    db.commit()


def delete_event(event_id):
    """Delete an event and its associated bookings."""
    db = get_db()
    db.execute("DELETE FROM events WHERE id = ?", (event_id,))
    db.commit()


def delete_booking(booking_id):
    """Delete one booking and let SQLite cascade its associated ticket."""
    db = get_db()
    cursor = db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
    db.commit()
    return cursor.rowcount == 1


def booking_exists(event_id, email):
    """Check whether an email already has a booking for this event."""
    db = get_db()
    return db.execute(
        "SELECT 1 FROM bookings WHERE event_id = ? AND email = ?",
        (event_id, email),
    ).fetchone() is not None


def create_booking(event_id, name, email, phone, customer_id=None):
    """Save a booking and its ticket together, returning both identifiers."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO bookings "
        "(event_id, customer_id, name, email, phone, ticket_price) "
        "SELECT id, ?, ?, ?, ?, price FROM events WHERE id = ?",
        (customer_id, name, email, phone, event_id),
    )
    booking_id = cursor.lastrowid
    ticket_code, ticket_hash = create_ticket_code(booking_id, event_id)
    db.execute(
        "INSERT INTO tickets (booking_id, event_id, token_hash) VALUES (?, ?, ?)",
        (booking_id, event_id, ticket_hash),
    )
    db.commit()
    return booking_id, ticket_code


def get_ticket_by_hash(ticket_hash):
    """Return ticket, customer, and event details for a stored ticket hash."""
    db = get_db()
    return db.execute(
        "SELECT tickets.booking_id, tickets.event_id, tickets.created_at AS ticket_created_at, "
        "tickets.redeemed_at, bookings.name, bookings.email, bookings.phone, "
        "bookings.ticket_price, bookings.created_at AS booked_at, "
        "events.title AS event_name, events.event_date, events.event_time, events.location "
        "FROM tickets "
        "JOIN bookings ON bookings.id = tickets.booking_id "
        "JOIN events ON events.id = tickets.event_id "
        "WHERE tickets.token_hash = ?",
        (ticket_hash,),
    ).fetchone()


def get_ticket_by_booking(booking_id, event_id):
    """Return a ticket by its booking and event identifiers."""
    db = get_db()
    return db.execute(
        "SELECT tickets.booking_id, tickets.event_id, "
        "tickets.created_at AS ticket_created_at, tickets.redeemed_at, "
        "bookings.name, bookings.email, bookings.phone, bookings.ticket_price, "
        "bookings.created_at AS booked_at, events.title AS event_name, "
        "events.event_date, events.event_time, events.location "
        "FROM tickets "
        "JOIN bookings ON bookings.id = tickets.booking_id "
        "JOIN events ON events.id = tickets.event_id "
        "WHERE tickets.booking_id = ? AND tickets.event_id = ?",
        (booking_id, event_id),
    ).fetchone()


def redeem_ticket(ticket_hash):
    """Atomically mark a ticket as redeemed only if it has not been used."""
    db = get_db()
    cursor = db.execute(
        "UPDATE tickets SET redeemed_at = CURRENT_TIMESTAMP "
        "WHERE token_hash = ? AND redeemed_at IS NULL",
        (ticket_hash,),
    )
    db.commit()
    return cursor.rowcount == 1


def get_dashboard_stats():
    """Return event, booking, message, and booked-ticket revenue totals."""
    db = get_db()
    row = db.execute(
        "SELECT "
        "(SELECT COUNT(*) FROM events) AS total_events, "
        "(SELECT COUNT(*) FROM bookings) AS total_bookings, "
        "(SELECT COUNT(*) FROM customers) AS total_customers, "
        "(SELECT COUNT(*) FROM contact_messages) AS total_contact_messages, "
        "(SELECT COALESCE(SUM(ticket_price), 0) FROM bookings) AS total_revenue"
    ).fetchone()
    return row


def get_monthly_booking_analytics(month_count=6):
    """Return booking totals for the most recent calendar months."""
    today = date.today()
    current_month = today.year * 12 + today.month - 1
    months = []
    for offset in range(month_count - 1, -1, -1):
        year, month_index = divmod(current_month - offset, 12)
        months.append(date(year, month_index + 1, 1))

    start_date = months[0].isoformat()
    next_month_index = current_month + 1
    end_year, end_month_index = divmod(next_month_index, 12)
    end_date = date(end_year, end_month_index + 1, 1).isoformat()

    db = get_db()
    rows = db.execute(
        "SELECT substr(created_at, 1, 7) AS booking_month, COUNT(*) AS booking_count "
        "FROM bookings WHERE created_at >= ? AND created_at < ? "
        "GROUP BY booking_month",
        (start_date, end_date),
    ).fetchall()
    booking_counts = {row["booking_month"]: row["booking_count"] for row in rows}
    counts = [booking_counts.get(month.strftime("%Y-%m"), 0) for month in months]
    largest_count = max(counts, default=0)

    return [
        {
            "label": month.strftime("%b"),
            "count": count,
            "height": max(5, round(count / largest_count * 100)) if largest_count else 5,
        }
        for month, count in zip(months, counts)
    ]


def get_weekly_booking_analytics():
    """Return booking totals for each day in the current Monday-to-Sunday week."""
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    week_days = [week_start + timedelta(days=offset) for offset in range(7)]
    week_end = week_start + timedelta(days=7)

    rows = get_db().execute(
        "SELECT substr(created_at, 1, 10) AS booking_day, COUNT(*) AS booking_count "
        "FROM bookings WHERE created_at >= ? AND created_at < ? "
        "GROUP BY booking_day",
        (week_start.isoformat(), week_end.isoformat()),
    ).fetchall()
    booking_counts = {row["booking_day"]: row["booking_count"] for row in rows}
    counts = [booking_counts.get(day.isoformat(), 0) for day in week_days]
    largest_count = max(counts, default=0)

    return [
        {
            "label": day.strftime("%a"),
            "count": count,
            "height": max(5, round(count / largest_count * 100)) if largest_count else 5,
        }
        for day, count in zip(week_days, counts)
    ]


def get_admin_events():
    """Return all events, including their booking counts."""
    db = get_db()
    return db.execute(
        "SELECT events.id, events.title, events.event_date, events.event_time, "
        "events.location, events.price, COUNT(bookings.id) AS booking_count "
        "FROM events LEFT JOIN bookings ON bookings.event_id = events.id "
        "GROUP BY events.id ORDER BY events.event_date DESC, events.id DESC"
    ).fetchall()


def get_admin_bookings(search=""):
    """Return bookings with event details, optionally filtered by name."""
    db = get_db()
    search_pattern = f"%{search}%"
    return db.execute(
        "SELECT bookings.id, bookings.name, bookings.email, bookings.phone, "
        "bookings.ticket_price, bookings.created_at, events.title AS event_name, "
        "events.event_date "
        "FROM bookings JOIN events ON events.id = bookings.event_id "
        "WHERE bookings.name LIKE ? COLLATE NOCASE "
        "OR events.title LIKE ? COLLATE NOCASE "
        "ORDER BY bookings.created_at DESC, bookings.id DESC",
        (search_pattern, search_pattern),
    ).fetchall()


def get_admin_booking(booking_id):
    """Return one booking with its event details, or None if absent."""
    db = get_db()
    return db.execute(
        "SELECT bookings.id, bookings.name, bookings.email, bookings.phone, "
        "bookings.ticket_price, bookings.created_at, events.id AS event_id, "
        "events.title AS event_name, events.event_date, events.event_time, "
        "events.location "
        "FROM bookings JOIN events ON events.id = bookings.event_id "
        "WHERE bookings.id = ?",
        (booking_id,),
    ).fetchone()


def get_admin_contact_messages():
    """Return all contact messages, newest first."""
    db = get_db()
    return db.execute(
        "SELECT id, full_name, email, subject, message, created_at "
        "FROM contact_messages ORDER BY created_at DESC, id DESC"
    ).fetchall()
