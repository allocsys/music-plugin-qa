import json
import tempfile
import unittest
from pathlib import Path

from tornado.testing import AsyncHTTPTestCase

from src.library import Library
from src.store import DiskStore
from src.webapp import make_app

KB_DIR = Path(__file__).resolve().parent.parent / "kb"
KEY = "test-admin-key"
NOTE = """---
plugin: Delay
setting: Feedback
kind: tutorial
title: Tutorial: feedback
---
## How it works
- Feedback repeats the echo.
## Style: Dub
- 50-70 percent.
"""


class WebTestCase(AsyncHTTPTestCase):
    admin_key = ""

    def get_app(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(KB_DIR, DiskStore(self.folder.name) if self.admin_key else None)
        return make_app(self.library, self.admin_key)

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

    def test_pages_are_mobile_ready_and_self_contained(self):
        for name in (("index", b"Plugin guide"), ("admin", b"Manage notes")):
            text = (KB_DIR.parent / "web" / f"{name[0]}.html").read_bytes()
            self.assertIn(name[1], text)
            self.assertIn(b'name="viewport"', text)
            self.assertIn(b'<html lang="en">', text)
            self.assertNotIn(b"<script src", text)  # all code is inline

    def test_guide_page_is_menu_only(self):
        page = self.fetch("/").body
        self.assertIn(b'role="radiogroup"', page)
        self.assertNotIn(b"<select", page)
        self.assertNotIn(b'type="text"', page)  # no typing on the guide
        self.assertIn(b'id="picker"', page)  # phones fold the picker away
        self.assertIn(b'id="change"', page)
        self.assertEqual(page.count(b'<details class="block'), 3)  # how, watch out, sources collapse
        self.assertIn(b"max-width: 639px", page)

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


class TestAdminOff(WebTestCase):
    def test_admin_does_not_exist_without_a_key(self):
        for path in ("/admin", "/api/admin/notes"):
            self.assertEqual(self.fetch(path, headers={"X-Admin-Key": "x"}).code, 404)
        put = self.fetch("/api/admin/notes/a.md", method="PUT", body=NOTE, headers={"X-Admin-Key": ""})
        self.assertEqual(put.code, 404)


class TestAdmin(WebTestCase):
    admin_key = KEY

    def call(self, method, path, body=None, key=KEY):
        headers = {"X-Admin-Key": key} if key is not None else {}
        return self.fetch(path, method=method, body=body, headers=headers, allow_nonstandard_methods=True)

    def test_page_is_served_but_the_api_needs_the_key(self):
        page = self.fetch("/admin")
        self.assertEqual(page.code, 200)
        self.assertIn(b"Manage notes", page.body)
        self.assertEqual(self.call("GET", "/api/admin/notes", key=None).code, 401)
        self.assertEqual(self.call("GET", "/api/admin/notes", key="nope").code, 401)
        self.assertEqual(self.call("GET", "/api/admin/notes").code, 200)

    def test_wrong_keys_are_throttled(self):
        codes = [self.call("GET", "/api/admin/notes", key="bad").code for _ in range(7)]
        self.assertEqual(codes, [401] * 5 + [429] * 2)
        self.assertEqual(self.call("GET", "/api/admin/notes").code, 429)  # even the right key waits

    def test_upload_shows_up_in_the_menus_and_can_be_removed(self):
        before = json.loads(self.fetch("/api/menu").body)["plugins"]
        self.assertNotIn("Delay", [p["name"] for p in before])
        saved = self.call("PUT", "/api/admin/notes/50-delay-feedback.md", NOTE)
        self.assertEqual(saved.code, 200)
        info = json.loads(saved.body)
        self.assertEqual((info["plugin"], info["setting"], info["styles"]), ("Delay", "Feedback", ["Dub"]))
        menu = json.loads(self.fetch("/api/menu").body)["plugins"]
        self.assertEqual(menu[-1]["name"], "Delay")
        advice = json.loads(self.fetch("/api/advice?plugin=Delay&setting=Feedback&style=Dub").body)
        self.assertTrue(advice["style_found"])
        listing = json.loads(self.call("GET", "/api/admin/notes").body)
        mine = [n for n in listing["notes"] if n["name"] == "50-delay-feedback.md"][0]
        self.assertEqual((mine["uploaded"], mine["builtin"]), (True, False))
        self.assertEqual(self.call("DELETE", "/api/admin/notes/50-delay-feedback.md").code, 200)
        self.assertEqual(self.fetch("/api/advice?plugin=Delay&setting=Feedback").code, 404)

    def test_check_only_does_not_save(self):
        res = self.call("PUT", "/api/admin/notes/50-delay-feedback.md?check=1", NOTE)
        self.assertEqual((res.code, json.loads(res.body)["saved"]), (200, False))
        self.assertEqual(self.fetch("/api/advice?plugin=Delay&setting=Feedback").code, 404)

    def test_bad_notes_and_names_are_refused_with_a_reason(self):
        bad = self.call("PUT", "/api/admin/notes/a.md", "no front matter")
        self.assertEqual(bad.code, 400)
        self.assertIn("front matter", json.loads(bad.body)["error"])
        self.assertEqual(self.call("PUT", "/api/admin/notes/Bad%20Name.md", NOTE).code, 400)
        self.assertEqual(self.call("PUT", "/api/admin/notes/notes.txt", NOTE).code, 400)
        self.assertEqual(self.call("PUT", "/api/admin/notes/a.md", b"\xff\xfe").code, 400)

    def test_an_upload_can_replace_a_built_in_note_and_removing_it_restores_it(self):
        original = json.loads(self.fetch("/api/advice?plugin=EQ&setting=Low+cut+(high-pass)").body)
        replacement = NOTE.replace("Delay", "EQ").replace("Feedback", "Low cut (high-pass)")
        self.assertEqual(self.call("PUT", "/api/admin/notes/01-eq-low-cut.md", replacement).code, 200)
        changed = json.loads(self.fetch("/api/advice?plugin=EQ&setting=Low+cut+(high-pass)").body)
        self.assertEqual(changed["how"][0]["text"], "Low cut (high-pass) repeats the echo.")
        self.assertEqual(self.call("DELETE", "/api/admin/notes/01-eq-low-cut.md").code, 200)
        again = json.loads(self.fetch("/api/advice?plugin=EQ&setting=Low+cut+(high-pass)").body)
        self.assertEqual(again["how"], original["how"])

    def test_deleting_something_not_uploaded_is_a_404(self):
        self.assertEqual(self.call("DELETE", "/api/admin/notes/01-eq-low-cut.md").code, 404)
        self.assertEqual(self.call("DELETE", "/api/admin/notes/none.md").code, 404)


if __name__ == "__main__":
    unittest.main()
