import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.database import get_db, init_db


class BookingValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.temp_dir.name) / "eventify-test.sqlite3"),
        )
        init_db(self.app)

        with self.app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO events "
                "(title, description, event_date, location) "
                "VALUES (?, ?, ?, ?)",
                ("Test Event", "A test event", "2027-01-01", "Test Venue"),
            )
            db.commit()

        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_one_letter_name_is_rejected_before_email_validation(self):
        response = self.client.post(
            "/events/1/book",
            data={
                "name": "A",
                "email": "not-an-email",
                "phone": "123",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"valid name", response.data)
        self.assertNotIn(b"valid email address", response.data)

    def test_homepage_event_discovery_links_to_existing_event_and_booking_flow(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'class="public-homepage"', response.data)
        self.assertIn(b'id="event-search"', response.data)
        self.assertIn(
            b'data-search="Test Event A test event Test Venue 2027-01-01"',
            response.data,
        )
        self.assertIn(b'href="/events/1"', response.data)

        event_details = self.client.get("/events/1")
        self.assertEqual(event_details.status_code, 200)
        self.assertIn(b"Test Event", event_details.data)
        self.assertIn(b"A test event", event_details.data)
        self.assertIn(b"2027-01-01", event_details.data)
        self.assertIn(b"12:00", event_details.data)
        self.assertIn(b"Test Venue", event_details.data)
        self.assertIn(b"Free", event_details.data)
        self.assertIn(b'data-fallback="/static/images/event-1.svg"', event_details.data)
        self.assertIn(b'href="/events/1/book"', event_details.data)

        booking_page = self.client.get("/events/1/book")
        self.assertEqual(booking_page.status_code, 200)
        self.assertIn(b"booking-event-panel", booking_page.data)
        self.assertIn(b"Test Event", booking_page.data)
        self.assertIn(b"A test event", booking_page.data)
        self.assertIn(b"2027-01-01", booking_page.data)
        self.assertIn(b"12:00", booking_page.data)
        self.assertIn(b"Test Venue", booking_page.data)
        self.assertIn(b"Free", booking_page.data)
        self.assertIn(b"Confirm Booking", booking_page.data)
        self.assertIn(b'href="/events/1"', booking_page.data)


if __name__ == "__main__":
    unittest.main()
