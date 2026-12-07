import os
import re
import secrets
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from app import create_app
from app.database import get_db, init_db
from app.models import get_weekly_booking_analytics


class AdminDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.temp_dir.name) / "eventify-admin-test.sqlite3"),
            ADMIN_USERNAME="event-admin",
            ADMIN_PASSWORD_HASH=generate_password_hash("CorrectHorseBattery9!"),
            SECRET_KEY="test-admin-session-secret",
        )
        init_db(self.app)

        with self.app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO events "
                "(title, description, event_date, event_time, location, price) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "Garden Party",
                    "An evening in the garden",
                    "2027-04-15",
                    "18:30",
                    "Rose Garden",
                    20.0,
                ),
            )
            db.execute(
                "INSERT INTO bookings "
                "(event_id, name, email, phone, ticket_price) "
                "VALUES (?, ?, ?, ?, ?)",
                (1, "Taylor Guest", "taylor@example.com", "1234567890", 20.0),
            )
            db.commit()

        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _csrf_token(self, response):
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def _login(self):
        login_page = self.client.get("/admin/login")
        response = self.client.post(
            "/admin/login",
            data={
                "csrf_token": self._csrf_token(login_page),
                "username": "event-admin",
                "password": "CorrectHorseBattery9!",
            },
        )
        self.assertEqual(response.status_code, 302)

    def test_dashboard_requires_login_and_login_requires_csrf(self):
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/login"))
        dashboard_route = self.client.get("/admin/dashboard")
        self.assertEqual(dashboard_route.status_code, 302)
        self.assertTrue(dashboard_route.headers["Location"].endswith("/admin/login"))
        self.assertEqual(self.client.get("/admin/messages").status_code, 302)
        self.assertEqual(self.client.get("/admin/bookings/1").status_code, 302)
        self.assertEqual(self.client.get("/events/create").status_code, 302)

    def test_authenticated_admin_pages_share_the_admin_sidebar(self):
        self._login()
        admin_pages = (
            "/admin/",
            "/admin/dashboard",
            "/admin/events/new",
            "/admin/events/1/edit",
            "/admin/bookings",
            "/admin/bookings/1",
            "/admin/messages",
            "/admin/tickets/verify/unrecognized-ticket",
        )

        for path in admin_pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'<aside class="dashboard-sidebar"', response.data)
        self.assertEqual(self.client.get("/admin/register").status_code, 404)

        response = self.client.post(
            "/admin/login",
            data={
                "username": "event-admin",
                "password": "CorrectHorseBattery9!",
            },
        )
        self.assertEqual(response.status_code, 400)

        login_page = self.client.get("/admin/login")
        response = self.client.post(
            "/admin/login",
            data={
                "csrf_token": self._csrf_token(login_page),
                "username": "event-admin",
                "password": "incorrect",
            },
        )
        self.assertIn(b"credentials are incorrect", response.data)

    def test_environment_credentials_allow_admin_login(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        password = secrets.token_urlsafe(24)
        environment = {
            "EVENTIFY_ADMIN_USERNAME": "configured-admin",
            "EVENTIFY_ADMIN_PASSWORD_HASH": generate_password_hash(password),
            "EVENTIFY_SECRET_KEY": secrets.token_hex(32),
        }

        with patch.dict(os.environ, environment):
            configured_app = create_app()

        configured_app.config.update(
            TESTING=True,
            DATABASE=str(Path(temp_dir.name) / "eventify-env-admin-test.sqlite3"),
        )
        init_db(configured_app)
        client = configured_app.test_client()
        login_page = client.get("/admin/login")
        csrf = self._csrf_token(login_page)

        rejected = client.post(
            "/admin/login",
            data={
                "csrf_token": csrf,
                "username": "configured-admin",
                "password": "incorrect",
            },
        )
        self.assertIn(b"credentials are incorrect", rejected.data)

        accepted = client.post(
            "/admin/login",
            data={
                "csrf_token": csrf,
                "username": "configured-admin",
                "password": password,
            },
        )
        self.assertEqual(accepted.status_code, 302)
        self.assertTrue(accepted.headers["Location"].endswith("/admin/"))
        self.assertEqual(client.get("/admin/").status_code, 200)

    def test_missing_password_hash_reports_configuration_instructions(self):
        self.app.config["ADMIN_PASSWORD_HASH"] = None
        login_page = self.client.get("/admin/login")
        response = self.client.post(
            "/admin/login",
            data={
                "csrf_token": self._csrf_token(login_page),
                "username": "event-admin",
                "password": "",
            },
        )

        self.assertIn(b"Admin login is not configured", response.data)
        self.assertIn(b"EVENTIFY_ADMIN_PASSWORD_HASH", response.data)

    def test_logout_clears_admin_session_and_requires_csrf(self):
        self._login()

        self.assertEqual(self.client.post("/admin/logout").status_code, 400)
        dashboard = self.client.get("/admin/")
        response = self.client.post(
            "/admin/logout",
            data={"csrf_token": self._csrf_token(dashboard)},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/login"))
        self.assertEqual(self.client.get("/admin/bookings").status_code, 302)

    def test_public_booking_remains_available_and_admin_sees_contact_details(self):
        self._login()

        response = self.client.post(
            "/events/1/book",
            data={
                "name": "Morgan Guest",
                "email": "morgan@example.com",
                "phone": "+1 555 123 4567",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Booking confirmed", response.data)

        bookings = self.client.get("/admin/bookings?q=Morgan")
        self.assertEqual(bookings.status_code, 200)
        self.assertIn(b"Morgan Guest", bookings.data)
        self.assertIn(b"morgan@example.com", bookings.data)
        self.assertIn(b"+1 555 123 4567", bookings.data)
        self.assertIn(b"Garden Party", bookings.data)
        booking_details = self.client.get("/admin/bookings/2")
        self.assertEqual(booking_details.status_code, 200)
        self.assertIn(b"Morgan Guest", booking_details.data)
        self.assertIn(b"Rose Garden", booking_details.data)
        self.assertIn(b"2027-04-15 at 18:30", booking_details.data)
        self.assertEqual(self.client.get("/admin/bookings/999").status_code, 404)

    def test_dashboard_contact_message_total_analytics_and_message_inbox(self):
        with self.app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO contact_messages (full_name, email, subject, message) "
                "VALUES (?, ?, ?, ?)",
                (
                    "Casey Member",
                    "casey@example.com",
                    "A community idea",
                    "Could we host a local maker event?",
                ),
            )
            db.execute(
                "INSERT INTO customers (name, email, password_hash) VALUES (?, ?, ?)",
                (
                    "Registered Member",
                    "registered@example.com",
                    generate_password_hash("test-only-password"),
                ),
            )
            db.commit()

        self._login()
        dashboard = self.client.get("/admin/dashboard")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Contact messages", dashboard.data)
        self.assertRegex(
            dashboard.data.decode(),
            r"Contact messages</span>\s*<strong>1</strong>",
        )
        self.assertRegex(
            dashboard.data.decode(),
            r"Registered users</span>\s*<strong>1</strong>",
        )
        self.assertIn(b"Booking activity", dashboard.data)
        self.assertIn(b"aria-label=\"Bookings by month", dashboard.data)
        self.assertIn(b"aria-label=\"Bookings by day for the current week\"", dashboard.data)

        messages = self.client.get("/admin/messages")
        self.assertEqual(messages.status_code, 200)
        self.assertIn(b"A community idea", messages.data)
        self.assertIn(b"Casey Member", messages.data)
        self.assertIn(b"Could we host a local maker event?", messages.data)

    def test_weekly_booking_analytics_counts_bookings_on_their_weekday(self):
        today = date.today()
        with self.app.app_context():
            get_db().execute(
                "UPDATE bookings SET created_at = ? WHERE id = 1",
                (f"{today.isoformat()} 12:00:00",),
            )
            get_db().commit()
            weekly_bookings = get_weekly_booking_analytics()

        self.assertEqual(len(weekly_bookings), 7)
        self.assertEqual(sum(day["count"] for day in weekly_bookings), 1)
        self.assertEqual(weekly_bookings[today.weekday()]["count"], 1)

    def test_booking_management_deletes_booking_and_invalidates_ticket(self):
        with self.app.app_context():
            get_db().execute(
                "INSERT INTO tickets (booking_id, event_id, token_hash) VALUES (?, ?, ?)",
                (1, 1, "test-booking-ticket-hash"),
            )
            get_db().commit()

        self.assertEqual(
            self.client.post("/admin/bookings/1/delete").status_code,
            302,
        )
        self._login()
        booking_list = self.client.get("/admin/bookings")
        self.assertIn(b"Delete", booking_list.data)
        self.assertEqual(
            self.client.post("/admin/bookings/1/delete").status_code,
            400,
        )
        deleted = self.client.post(
            "/admin/bookings/1/delete",
            data={"csrf_token": self._csrf_token(booking_list)},
        )
        self.assertEqual(deleted.status_code, 302)
        self.assertEqual(self.client.get("/admin/bookings/1").status_code, 404)

        with self.app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0],
                0,
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0],
                0,
            )

    def test_dashboard_search_event_management_and_public_pages(self):
        self._login()
        create_page = self.client.get("/events/create")
        self.assertEqual(create_page.status_code, 200)
        self.assertEqual(
            self.client.post(
                "/events/create",
                data={
                    "title": "No CSRF",
                    "description": "Should not be saved",
                    "event_date": "2027-05-01",
                    "event_time": "12:00",
                    "location": "Venue",
                    "price": "0",
                },
            ).status_code,
            400,
        )
        create_page = self.client.get("/events/create")
        created_public_form = self.client.post(
            "/events/create",
            data={
                "csrf_token": self._csrf_token(create_page),
                "title": "Admin-created through existing form",
                "description": "Existing form remains available to admins",
                "event_date": "2027-05-01",
                "event_time": "12:00",
                "location": "Venue",
                "price": "0",
            },
        )
        self.assertEqual(created_public_form.status_code, 302)

        dashboard = self.client.get("/admin/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Garden Party", dashboard.data)
        self.assertIn(b"Total bookings", dashboard.data)
        self.assertIn(b"20.00", dashboard.data)

        bookings = self.client.get("/admin/bookings?q=Taylor")
        self.assertIn(b"Taylor Guest", bookings.data)
        self.assertIn(b"Garden Party", bookings.data)
        self.assertIn(b"#1", bookings.data)
        self.assertIn(b"20.00", bookings.data)
        self.assertIn(b"Taylor Guest", self.client.get("/admin/bookings?q=Garden").data)

        create_page = self.client.get("/admin/events/new")
        csrf = self._csrf_token(create_page)
        invalid = self.client.post(
            "/admin/events/new",
            data={
                "csrf_token": csrf,
                "title": "Bad event",
                "description": "Invalid date",
                "event_date": "not-a-date",
                "event_time": "18:30",
                "location": "Venue",
                "price": "5",
                "image_url": "",
            },
        )
        self.assertIn(b"valid event date", invalid.data)

        create_page = self.client.get("/admin/events/new")
        created = self.client.post(
            "/admin/events/new",
            data={
                "csrf_token": self._csrf_token(create_page),
                "title": "Jazz Night",
                "description": "Live jazz music",
                "event_date": "2027-05-02",
                "event_time": "19:30",
                "location": "Blue Room",
                "price": "35.50",
                "image_url": "",
            },
        )
        self.assertEqual(created.status_code, 302)

        with self.app.app_context():
            event_id = get_db().execute(
                "SELECT id FROM events WHERE title = ?",
                ("Jazz Night",),
            ).fetchone()["id"]

        edit_page = self.client.get(f"/admin/events/{event_id}/edit")
        edited = self.client.post(
            f"/admin/events/{event_id}/edit",
            data={
                "csrf_token": self._csrf_token(edit_page),
                "title": "Jazz Night Updated",
                "description": "Updated music event",
                "event_date": "2027-05-03",
                "event_time": "20:00",
                "location": "Blue Room",
                "price": "40",
                "image_url": "",
            },
        )
        self.assertEqual(edited.status_code, 302)
        self.assertIn(b"Jazz Night Updated", self.client.get("/admin/").data)

        dashboard = self.client.get("/admin/")
        deleted = self.client.post(
            f"/admin/events/{event_id}/delete",
            data={"csrf_token": self._csrf_token(dashboard)},
        )
        self.assertEqual(deleted.status_code, 302)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/events/1").status_code, 200)
        self.assertEqual(self.client.get("/events/1/book").status_code, 200)


if __name__ == "__main__":
    unittest.main()
