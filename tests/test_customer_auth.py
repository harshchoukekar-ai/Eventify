import re
import secrets
import sqlite3
import tempfile
import unittest
from pathlib import Path

from werkzeug.security import check_password_hash

from app import create_app
from app.database import get_db, init_db


class CustomerAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.temp_dir.name) / "eventify-customer-test.sqlite3"),
            SECRET_KEY="test-customer-session-secret",
        )
        init_db(self.app)

        with self.app.app_context():
            get_db().execute(
                "INSERT INTO events "
                "(title, description, event_date, event_time, location, price) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "Community Picnic",
                    "A day together",
                    "2027-08-12",
                    "12:00",
                    "Riverside Park",
                    15.0,
                ),
            )
            get_db().commit()

        self.client = self.app.test_client()
        self.password = secrets.token_urlsafe(18)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _csrf_token(self, response):
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def _register(self, client=None, email="sam@example.com"):
        client = client or self.client
        page = client.get("/register")
        return client.post(
            "/register",
            data={
                "csrf_token": self._csrf_token(page),
                "name": "Sam Rivera",
                "email": email,
                "password": self.password,
                "password_confirmation": self.password,
            },
        )

    def test_auth_pages_use_shared_theme_and_link_to_each_other(self):
        login_page = self.client.get("/login")
        self.assertIn(
            b'class="public-homepage customer-auth-page customer-login-page"',
            login_page.data,
        )
        self.assertIn(b'href="/register">Create an account</a>', login_page.data)

        register_page = self.client.get("/register")
        self.assertIn(
            b'class="public-homepage customer-auth-page customer-register-page"',
            register_page.data,
        )
        self.assertIn(b'href="/login">Log in</a>', register_page.data)

    def test_registration_hashes_password_and_rejects_duplicate_email(self):
        response = self._register()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/my-bookings"))
        self.assertIn(b"No bookings yet", self.client.get("/my-bookings").data)
        admin_response = self.client.get("/admin/")
        self.assertEqual(admin_response.status_code, 302)
        self.assertTrue(admin_response.headers["Location"].endswith("/admin/login"))
        self.assertEqual(self.client.get("/admin/register").status_code, 404)

        with self.app.app_context():
            customer = get_db().execute(
                "SELECT name, email, password_hash FROM customers"
            ).fetchone()
        self.assertEqual(customer["name"], "Sam Rivera")
        self.assertEqual(customer["email"], "sam@example.com")
        self.assertNotEqual(customer["password_hash"], self.password)
        self.assertTrue(check_password_hash(customer["password_hash"], self.password))

        other_client = self.app.test_client()
        duplicate = self._register(other_client, email="SAM@example.com")
        self.assertEqual(duplicate.status_code, 200)
        self.assertIn(b"already exists", duplicate.data)
        self.assertEqual(
            get_db_count(self.app, "SELECT COUNT(*) FROM customers"),
            1,
        )

    def test_registration_validates_password_and_csrf(self):
        page = self.client.get("/register")
        token = self._csrf_token(page)
        missing_csrf = self.client.post(
            "/register",
            data={
                "name": "Sam Rivera",
                "email": "sam@example.com",
                "password": self.password,
                "password_confirmation": self.password,
            },
        )
        self.assertEqual(missing_csrf.status_code, 400)

        short_password = self.client.post(
            "/register",
            data={
                "csrf_token": token,
                "name": "Sam Rivera",
                "email": "sam@example.com",
                "password": "short",
                "password_confirmation": "short",
            },
        )
        self.assertIn(b"between 12 and 128 characters", short_password.data)

        mismatched = self.client.post(
            "/register",
            data={
                "csrf_token": token,
                "name": "Sam Rivera",
                "email": "sam@example.com",
                "password": self.password,
                "password_confirmation": "DifferentPassword2027!",
            },
        )
        self.assertIn(b"Passwords do not match", mismatched.data)
        self.assertEqual(
            get_db_count(self.app, "SELECT COUNT(*) FROM customers"),
            0,
        )

    def test_login_logout_and_customer_page_authorization(self):
        self._register()
        bookings = self.client.get("/my-bookings")
        logout = self.client.post(
            "/logout",
            data={"csrf_token": self._csrf_token(bookings)},
        )
        self.assertEqual(logout.status_code, 302)
        protected = self.client.get("/my-bookings")
        self.assertEqual(protected.status_code, 302)

        login_url = protected.headers["Location"]
        login_page = self.client.get(login_url)
        csrf = self._csrf_token(login_page)
        wrong_password = self.client.post(
            login_url,
            data={
                "csrf_token": csrf,
                "email": "sam@example.com",
                "password": "incorrect",
            },
        )
        self.assertIn(b"Email or password is incorrect", wrong_password.data)

        login = self.client.post(
            login_url,
            data={
                "csrf_token": csrf,
                "email": "SAM@example.com",
                "password": self.password,
            },
        )
        self.assertEqual(login.status_code, 302)
        self.assertTrue(login.headers["Location"].endswith("/my-bookings"))
        self.assertEqual(self.client.get("/my-bookings").status_code, 200)

    def test_signed_in_booking_uses_customer_identity_and_appears_in_my_bookings(self):
        self._register()
        booking_page = self.client.get("/events/1/book")
        self.assertRegex(
            booking_page.data.decode(),
            r'value="Sam Rivera"\s+readonly',
        )
        self.assertRegex(
            booking_page.data.decode(),
            r'value="sam@example.com"\s+readonly',
        )

        response = self.client.post(
            "/events/1/book",
            data={
                "name": "Someone Else",
                "email": "other@example.com",
                "phone": "+1 555 123 4567",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Booking confirmed", response.data)
        self.assertIn(b"Sam Rivera", response.data)
        original_ticket_match = re.search(
            rb'href="/tickets/([^/]+)/download"',
            response.data,
        )
        self.assertIsNotNone(original_ticket_match)
        original_ticket_code = original_ticket_match.group(1).decode()

        with self.app.app_context():
            booking = get_db().execute(
                "SELECT customer_id, name, email FROM bookings"
            ).fetchone()
        self.assertEqual(booking["customer_id"], 1)
        self.assertEqual(booking["name"], "Sam Rivera")
        self.assertEqual(booking["email"], "sam@example.com")

        my_bookings = self.client.get("/my-bookings")
        self.assertIn(b"Community Picnic", my_bookings.data)
        self.assertIn(b"Riverside Park", my_bookings.data)
        self.assertIn(b"BOOKING #1", my_bookings.data)
        self.assertIn(b"Booked", my_bookings.data)
        self.assertIn(b'href="/my-bookings/1/ticket"', my_bookings.data)
        self.assertIn(b"2027-08-12", my_bookings.data)
        self.assertIn("₹15.00".encode("utf-8"), my_bookings.data)

        reissued_ticket = self.client.get("/my-bookings/1/ticket")
        self.assertEqual(reissued_ticket.status_code, 200)
        self.assertIn(b"Community Picnic", reissued_ticket.data)
        self.assertIn(b"data:image/png;base64,", reissued_ticket.data)
        reissued_ticket_match = re.search(
            rb'href="/tickets/([^/]+)/download"',
            reissued_ticket.data,
        )
        self.assertIsNotNone(reissued_ticket_match)
        reissued_ticket_code = reissued_ticket_match.group(1).decode()
        self.assertEqual(
            self.client.get(f"/tickets/{reissued_ticket_code}").status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/tickets/{original_ticket_code}").status_code,
            200,
        )

        another_customer = self.app.test_client()
        self._register(client=another_customer, email="another@example.com")
        self.assertEqual(
            another_customer.get("/my-bookings/1/ticket").status_code,
            404,
        )

    def test_guest_booking_remains_unlinked_to_customer_account(self):
        response = self.app.test_client().post(
            "/events/1/book",
            data={
                "name": "Guest Member",
                "email": "guest@example.com",
                "phone": "1234567890",
            },
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            booking = get_db().execute(
                "SELECT customer_id FROM bookings"
            ).fetchone()
        self.assertIsNone(booking["customer_id"])

    def test_legacy_database_migration_preserves_existing_bookings(self):
        legacy_path = Path(self.temp_dir.name) / "eventify-legacy.sqlite3"
        legacy = sqlite3.connect(legacy_path)
        legacy.executescript(
            """
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                event_date TEXT NOT NULL,
                location TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE,
                phone TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (event_id, email)
            );
            INSERT INTO events (title, description, event_date, location)
            VALUES ('Legacy Event', 'Keep this event', '2027-09-10', 'Old Hall');
            INSERT INTO bookings (event_id, name, email, phone)
            VALUES (1, 'Legacy Customer', 'legacy@example.com', '1234567890');
            """
        )
        legacy.commit()
        legacy.close()

        self.app.config["DATABASE"] = str(legacy_path)
        init_db(self.app)

        with self.app.app_context():
            columns = {
                row["name"] for row in get_db().execute("PRAGMA table_info(bookings)")
            }
            preserved = get_db().execute(
                "SELECT name, email, customer_id FROM bookings WHERE id = 1"
            ).fetchone()
        self.assertIn("customer_id", columns)
        self.assertEqual(preserved["name"], "Legacy Customer")
        self.assertEqual(preserved["email"], "legacy@example.com")
        self.assertIsNone(preserved["customer_id"])


def get_db_count(app, query):
    with app.app_context():
        return get_db().execute(query).fetchone()[0]


if __name__ == "__main__":
    unittest.main()
