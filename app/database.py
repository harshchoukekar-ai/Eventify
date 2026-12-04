"""SQLite database connection helpers."""

import sqlite3
from pathlib import Path

from flask import g


def get_db(app=None):
    """Return a SQLite connection for the current Flask request."""
    if app is not None:
        database_path = app.config["DATABASE"]
    else:
        from flask import current_app

        database_path = current_app.config["DATABASE"]

    if "db" not in g:
        g.db = sqlite3.connect(database_path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")

    return g.db


def close_db(error=None):
    """Close the SQLite connection at the end of a request."""
    db = g.pop("db", None)

    if db is not None:
        db.close()


def init_db(app):
    """Initialize the SQLite database file."""
    with app.app_context():
        db = get_db(app)
        schema_path = Path(app.root_path) / "schema.sql"
        db.executescript(schema_path.read_text(encoding="utf-8"))
        columns = {
            row["name"] for row in db.execute("PRAGMA table_info(events)")
        }
        if "image_url" not in columns:
            db.execute(
                "ALTER TABLE events "
                "ADD COLUMN image_url TEXT NOT NULL DEFAULT ''"
            )
        if "price" not in columns:
            db.execute(
                "ALTER TABLE events "
                "ADD COLUMN price REAL NOT NULL DEFAULT 0"
            )
        if "event_time" not in columns:
            db.execute(
                "ALTER TABLE events "
                "ADD COLUMN event_time TEXT NOT NULL DEFAULT '12:00'"
            )
        booking_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(bookings)")
        }
        if "ticket_price" not in booking_columns:
            db.execute(
                "ALTER TABLE bookings "
                "ADD COLUMN ticket_price REAL NOT NULL DEFAULT 0"
            )
            db.execute(
                "UPDATE bookings SET ticket_price = COALESCE("
                "(SELECT price FROM events WHERE events.id = bookings.event_id), 0)"
            )
        booking_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(bookings)")
        }
        if "customer_id" not in booking_columns:
            db.execute(
                "ALTER TABLE bookings "
                "ADD COLUMN customer_id INTEGER "
                "REFERENCES customers(id) ON DELETE SET NULL"
            )
        db.commit()
