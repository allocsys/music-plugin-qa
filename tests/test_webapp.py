import json
import unittest
from pathlib import Path

from tornado.testing import AsyncHTTPTestCase

from src.kb import KnowledgeBase
from src.webapp import make_app

KB_DIR = Path(__file__).resolve().parent.parent / "kb"


class WebTestCase(AsyncHTTPTestCase):
    def get_app(self):
        return make_app(KnowledgeBase.load(KB_DIR))

    def get_json(self, path):
        res = self.fetch(path)
        return res, json.loads(res.body)


class TestRoutes(WebTestCase):
    def test_page_and_health(self):
        page = self.fetch("/")
        self.assertEqual(page.code, 200)
        self.assertIn("text/html", page.headers["Content-Type"])
        self.assertIn(b"Plugin guide", page.body)
        res, body = self.get_json("/healthz")
        self.assertEqual((res.code, body["ok"]), (200, True))
        self.assertGreaterEqual(body["sources"], 9)
        self.assertEqual(self.fetch("/healthz", method="HEAD").code, 200)

    def test_menu(self):
        res, body = self.get_json("/api/menu")
        self.assertEqual(res.code, 200)
        self.assertEqual([p["name"] for p in body["plugins"]], ["EQ", "Compressor", "Reverb"])

    def test_advice_for_a_style(self):
        res, body = self.get_json("/api/advice?plugin=EQ&setting=Low+cut+(high-pass)&style=Hip-hop")
        self.assertEqual(res.code, 200)
        self.assertEqual(body["style"], "Hip-hop")
        self.assertTrue(body["style_found"] and body["how"] and body["sources"])
        self.assertTrue(all(1 <= p["source"] <= len(body["sources"]) for p in body["how"] + body["style_points"]))

    def test_advice_without_a_style(self):
        res, body = self.get_json("/api/advice?plugin=Reverb&setting=Pre-delay")
        self.assertEqual(res.code, 200)
        self.assertEqual((body["style"], body["style_points"]), (None, []))

    def test_missing_or_unknown_choices(self):
        self.assertEqual(self.get_json("/api/advice?plugin=EQ")[0].code, 400)
        self.assertEqual(self.get_json("/api/advice")[0].code, 400)
        res, body = self.get_json("/api/advice?plugin=Delay&setting=Time")
        self.assertEqual(res.code, 404)
        self.assertIn("error", body)

    def test_unknown_style_still_answers_generally(self):
        res, body = self.get_json("/api/advice?plugin=EQ&setting=Muddiness+(low+mids)&style=Jazz")
        self.assertEqual(res.code, 200)
        self.assertFalse(body["style_found"])
        self.assertTrue(body["how"])

    def test_unknown_route_and_security_headers(self):
        res = self.fetch("/nope")
        self.assertEqual(res.code, 404)
        self.assertEqual(json.loads(res.body)["error"], "Not found.")
        home = self.fetch("/")
        self.assertEqual(home.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(home.headers["X-Frame-Options"], "DENY")


if __name__ == "__main__":
    unittest.main()
