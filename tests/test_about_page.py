import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.database import init_db


class AboutPageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.temp_dir.name) / "eventify-about-test.sqlite3"),
        )
        init_db(self.app)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_about_page_renders_content_and_navigation(self):
        response = self.client.get("/about")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'class="public-homepage about-page"', response.data)
        self.assertIn(b"WHAT IS EVENTIFY?", response.data)
        self.assertIn(b"OUR MISSION", response.data)
        self.assertIn(b"THE EVENTIFY EXPERIENCE", response.data)
        self.assertIn(b"WHY CHOOSE EVENTIFY?", response.data)
        self.assertIn(b'href="/#events"', response.data)

    def test_public_pages_link_to_the_about_route(self):
        homepage = self.client.get("/")
        contact_page = self.client.get("/contact")

        self.assertEqual(homepage.status_code, 200)
        self.assertEqual(contact_page.status_code, 200)
        self.assertIn(b'href="/about">About</a>', homepage.data)
        self.assertIn(b'href="/about">About</a>', contact_page.data)


if __name__ == "__main__":
    unittest.main()
