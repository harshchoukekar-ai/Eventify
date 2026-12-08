import base64
import re
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image
from werkzeug.security import generate_password_hash

from app import create_app
from app.database import get_db, init_db
from app.tickets import decode_ticket_code, hash_ticket_code


class TicketSystemTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.temp_dir.name) / "eventify-ticket-test.sqlite3"),
            SECRET_KEY="test-ticket-signing-secret",
            ADMIN_USERNAME="ticket-admin",
            ADMIN_PASSWORD_HASH=generate_password_hash("TicketAdminPassword9!"),
        )
        init_db(self.app)

        with self.app.app_context():
            get_db().execute(
                "INSERT INTO events "
                "(title, description, event_date, event_time, location, price) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "Sunset Sessions",
                    "An evening of live music",
                    "2027-07-14",
                    "19:30",
                    "Riverside Park",
                    25.0,
                ),
            )
            get_db().commit()

        self.client = self.app.test_client()
        self.booking_data = {
            "name": "Avery Taylor",
            "email": "avery@example.com",
            "phone": "+1 555 123 4567",
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def _ticket_code_from_page(self, response):
        match = re.search(rb'href="/tickets/([^/]+)/download"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def _csrf_token(self, response):
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def test_booking_creates_signed_unique_qr_and_downloadable_pdf(self):
        response = self.client.post("/events/1/book", data=self.booking_data)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Booking confirmed", response.data)
        self.assertIn(b'class="ticket-body"', response.data)
        self.assertIn(b"Avery Taylor", response.data)
        self.assertIn(b"Sunset Sessions", response.data)
        self.assertIn(b"2027-07-14", response.data)
        self.assertIn(b"19:30", response.data)
        self.assertIn(b"Riverside Park", response.data)
        self.assertIn("₹25.00".encode("utf-8"), response.data)
        self.assertIn(b"SCAN FOR EVENT CHECK-IN", response.data)
        self.assertIn(b"Download ticket as PDF", response.data)
        self.assertNotIn(b"avery@example.com", response.data)
        self.assertNotIn(b"+1 555 123 4567", response.data)

        image_match = re.search(
            rb'data:image/png;base64,([^"]+)',
            response.data,
        )
        self.assertIsNotNone(image_match)
        qr_image = Image.open(BytesIO(base64.b64decode(image_match.group(1))))
        self.assertEqual(qr_image.format, "PNG")
        self.assertGreater(qr_image.width, 100)

        ticket_code = self._ticket_code_from_page(response)
        with self.app.app_context():
            payload = decode_ticket_code(ticket_code)
            saved_ticket = get_db().execute(
                "SELECT booking_id, event_id, token_hash FROM tickets"
            ).fetchone()
        self.assertEqual(payload["booking_id"], saved_ticket["booking_id"])
        self.assertEqual(payload["event_id"], 1)
        self.assertEqual(saved_ticket["token_hash"], hash_ticket_code(ticket_code))
        replacement = "A" if ticket_code[-1] != "A" else "B"
        tampered_code = ticket_code[:-1] + replacement
        self.assertEqual(
            self.client.get(f"/tickets/{tampered_code}").status_code,
            404,
        )

        pdf = self.client.get(f"/tickets/{ticket_code}/download")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, "application/pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF-"))
        self.assertIn("attachment", pdf.headers["Content-Disposition"])

        with self.app.app_context():
            get_db().execute(
                "INSERT INTO events "
                "(title, description, event_date, event_time, location, price) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("Sunday Brunch", "A relaxed gathering", "2027-07-20", "11:00", "Town Hall", 0),
            )
            get_db().commit()
        second_booking = self.client.post("/events/2/book", data=self.booking_data)
        second_ticket_code = self._ticket_code_from_page(second_booking)
        self.assertNotEqual(ticket_code, second_ticket_code)

    def test_ticket_verification_is_admin_only_and_can_only_redeem_once(self):
        booking = self.client.post("/events/1/book", data=self.booking_data)
        ticket_code = self._ticket_code_from_page(booking)
        verify_path = f"/admin/tickets/verify/{ticket_code}"

        protected = self.client.get(verify_path)
        self.assertEqual(protected.status_code, 302)
        login_url = protected.headers["Location"]
        login_page = self.client.get(login_url)
        login = self.client.post(
            login_url,
            data={
                "csrf_token": self._csrf_token(login_page),
                "username": "ticket-admin",
                "password": "TicketAdminPassword9!",
            },
        )
        self.assertEqual(login.status_code, 302)
        self.assertIn("/admin/tickets/verify/", login.headers["Location"])

        ready = self.client.get(verify_path)
        self.assertIn(b"Ready for check-in", ready.data)
        self.assertEqual(self.client.post(verify_path).status_code, 400)
        csrf_token = self._csrf_token(ready)

        redeemed = self.client.post(
            verify_path,
            data={"csrf_token": csrf_token},
        )
        self.assertIn(b"Ticket verified", redeemed.data)
        self.assertIn(b"marked as used", redeemed.data)

        repeated = self.client.post(
            verify_path,
            data={"csrf_token": csrf_token},
        )
        self.assertIn(b"Ticket was already redeemed", repeated.data)

        with self.app.app_context():
            redeemed_at = get_db().execute(
                "SELECT redeemed_at FROM tickets"
            ).fetchone()["redeemed_at"]
        self.assertIsNotNone(redeemed_at)


if __name__ == "__main__":
    unittest.main()
