import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.database import get_db, init_db


class ContactPageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.temp_dir.name) / "eventify-contact-test.sqlite3"),
            SECRET_KEY="test-contact-session-secret",
        )
        init_db(self.app)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _csrf_token(self, response):
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def _valid_message(self, csrf_token):
        return {
            "csrf_token": csrf_token,
            "full_name": "Jordan Lee",
            "email": "Jordan.Lee@Example.com",
            "subject": "Event partnership",
            "message": "I would love to talk about hosting a community event.",
        }

    def test_contact_message_is_saved_and_success_is_shown(self):
        page = self.client.get("/contact")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'class="public-homepage contact-theme"', page.data)
        self.assertIn(b"Full name", page.data)
        self.assertIn(b"Subject", page.data)
        response = self.client.post(
            "/contact",
            data=self._valid_message(self._csrf_token(page)),
        )

        self.assertEqual(response.status_code, 302)
        success = self.client.get(response.headers["Location"])
        self.assertIn(b"Your message is on its way", success.data)

        with self.app.app_context():
            saved_message = get_db().execute(
                "SELECT full_name, email, subject, message FROM contact_messages"
            ).fetchone()

        self.assertEqual(saved_message["full_name"], "Jordan Lee")
        self.assertEqual(saved_message["email"], "jordan.lee@example.com")
        self.assertEqual(saved_message["subject"], "Event partnership")
        self.assertEqual(
            saved_message["message"],
            "I would love to talk about hosting a community event.",
        )

    def test_invalid_email_is_not_saved(self):
        page = self.client.get("/contact")
        form_data = self._valid_message(self._csrf_token(page))
        form_data["email"] = "not-an-email"

        response = self.client.post("/contact", data=form_data)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"valid email address", response.data)
        with self.app.app_context():
            count = get_db().execute(
                "SELECT COUNT(*) AS count FROM contact_messages"
            ).fetchone()["count"]
        self.assertEqual(count, 0)

    def test_contact_form_requires_csrf_token(self):
        response = self.client.post("/contact", data=self._valid_message(""))
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
