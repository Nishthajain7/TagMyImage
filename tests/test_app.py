import os
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from wikimedia import WikimediaAPI


class TagMyImageTests(unittest.TestCase):
    def test_media_info_statements_return_existing_p180_ids(self):
        entity = {
            "statements": {
                "P180": [
                    {
                        "mainsnak": {
                            "datavalue": {
                                "value": {
                                    "entity-type": "item",
                                    "numeric-id": 68763,
                                    "id": "Q68763",
                                }
                            }
                        }
                    }
                ]
            }
        }
        self.assertEqual(WikimediaAPI._get_p180_ids(entity), ["Q68763"])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-key",
                "DATABASE": os.path.join(self.tempdir.name, "test.sqlite3"),
                "DEFAULT_CATEGORY": "Category:Test",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.tempdir.cleanup()

    def post_json(self, path, payload):
        return self.client.post(
            path,
            json=payload,
            headers={"X-Requested-With": "fetch"},
        )

    def test_homepage_renders_default_category_and_demo_mode(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"TagMyImage", response.data)
        self.assertIn(b"Category:Test", response.data)
        self.assertIn(b"Demo mode", response.data)
        self.assertIn(b'category-results', response.data)

    def test_autocomplete_preserves_existing_depicts_as_disabled_suggestions(self):
        with open("static/app.js", encoding="utf-8") as app_js:
            source = app_js.read()
        self.assertIn("alreadyExists", source)
        self.assertIn("already depicts this image", source)
        self.assertIn("aria-disabled", source)

    @patch("app.WikimediaAPI.search_categories")
    def test_category_search_adds_category_prefix(self, search_categories):
        search_categories.return_value = [
            {
                "title": "Category:Heritage monuments in India",
                "label": "Heritage monuments in India",
            }
        ]
        response = self.client.get("/api/categories?q=Heritage monuments")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["categories"][0]["title"],
            "Category:Heritage monuments in India",
        )
        search_categories.assert_called_once_with("Heritage monuments")

    @patch("app.WikimediaAPI.random_image")
    def test_image_load_stores_server_side_current_file(self, random_image):
        random_image.return_value = {
            "pageid": 123,
            "title": "File:Monument.jpg",
            "description": "A monument",
            "categories": [],
            "image_url": "https://upload.wikimedia.org/example.jpg",
            "source_url": "https://commons.wikimedia.org/wiki/File:Monument.jpg",
            "existing_depicts": [],
        }
        response = self.client.get("/api/image?category=Category:Test")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["pageid"], 123)
        random_image.assert_called_once()

    @patch("app.WikimediaAPI.add_depicts")
    def test_demo_save_awards_points_without_live_edit(self, add_depicts):
        with self.client.session_transaction() as browser_session:
            browser_session["current_image"] = {"pageid": 123, "title": "File:test.jpg"}
            browser_session["demo_mode"] = True
        response = self.post_json("/api/save", {"item_ids": ["Q42", "Q5"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["points"], 20)
        self.assertEqual(response.json["score"], 20)
        add_depicts.assert_not_called()

    def test_save_requires_one_to_five_distinct_valid_items(self):
        with self.client.session_transaction() as browser_session:
            browser_session["current_image"] = {"pageid": 123, "title": "File:test.jpg"}
            browser_session["demo_mode"] = True
        response = self.post_json("/api/save", {"item_ids": ["Q42", "Q42"]})
        self.assertEqual(response.status_code, 400)

    def test_live_mode_requires_wikimedia_login(self):
        response = self.post_json("/api/mode", {"demo_mode": False})
        self.assertEqual(response.status_code, 401)

    def test_skip_resets_streak(self):
        with self.client.session_transaction() as browser_session:
            browser_session["streak"] = 4
        response = self.post_json("/api/skip", {})
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as browser_session:
            self.assertEqual(browser_session["streak"], 0)
            self.assertNotIn("current_image", browser_session)


if __name__ == "__main__":
    unittest.main()
