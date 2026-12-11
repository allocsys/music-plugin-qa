"""The web app: a page with menus, and a small JSON API over the knowledge base.

Routes:
  GET /                the page
  GET /healthz         liveness probe
  GET /api/menu        plugins, settings and styles
  GET /api/advice      ?plugin=EQ&setting=Low+cut+(high-pass)&style=Hip-hop (style optional)

With an admin key set (ADMIN_KEY), the owner can manage notes. Every admin call sends the
key in an X-Admin-Key header; without a key all of these answer 404:
  GET    /admin                       the upload page
  GET    /api/admin/notes             every note, built-in and uploaded
  PUT    /api/admin/notes/<name>.md   save a note (body = the Markdown); ?check=1 only validates
  DELETE /api/admin/notes/<name>.md   remove an uploaded note
"""
from __future__ import annotations

import asyncio
import hmac
import time
from pathlib import Path

import tornado.web

from .kb import KBError
from .library import MAX_NOTE_BYTES, Library
from .store import StoreError

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
INDEX_HTML = WEB_DIR / "index.html"
ADMIN_HTML = WEB_DIR / "admin.html"
MAX_PARAM = 100
ADMIN_FAILS = 5  # wrong keys allowed per IP in the window below
ADMIN_WINDOW_SECONDS = 600


class FailureLimiter:
    """Counts wrong admin keys per IP; blocks an IP after too many in a window."""

    def __init__(self, limit: int = ADMIN_FAILS, window: float = ADMIN_WINDOW_SECONDS):
        self.limit, self.window = limit, window
        self._fails: dict[str, list[float]] = {}

    def _recent(self, ip: str, now: float) -> list[float]:
        recent = [t for t in self._fails.get(ip, []) if now - t < self.window]
        if recent:
            self._fails[ip] = recent
        else:
            self._fails.pop(ip, None)
        return recent

    def blocked(self, ip: str, now: float | None = None) -> bool:
        return len(self._recent(ip, time.time() if now is None else now)) >= self.limit

    def fail(self, ip: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._recent(ip, now)
        self._fails.setdefault(ip, []).append(now)
        if len(self._fails) > 1000:  # keep memory bounded
            for key in list(self._fails)[:500]:
                self._fails.pop(key, None)


class BaseHandler(tornado.web.RequestHandler):
    @property
    def library(self) -> Library:
        return self.application.settings["library"]

    @property
    def kb(self):
        return self.library.kb

    def set_default_headers(self) -> None:
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("X-Frame-Options", "DENY")
        self.set_header("Referrer-Policy", "no-referrer")
        self.set_header("Cache-Control", "no-store")

    def fail(self, status: int, message: str) -> None:
        self.set_status(status)
        self.finish({"error": message})

    def write_error(self, status_code: int, **kwargs) -> None:
        message = "Something went wrong. Please try again." if status_code >= 500 else self._reason
        self.finish({"error": message})


class IndexHandler(BaseHandler):
    def get(self) -> None:
        try:
            page = INDEX_HTML.read_bytes()
        except OSError:
            raise tornado.web.HTTPError(500)
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.finish(page)

    def head(self) -> None:
        self.set_header("Content-Type", "text/html; charset=utf-8")


class HealthHandler(BaseHandler):
    def get(self) -> None:
        self.finish({"ok": True, "sources": len(self.kb.entries)})

    def head(self) -> None:
        self.set_status(200)


class MenuHandler(BaseHandler):
    def get(self) -> None:
        self.finish(self.kb.menu())


class AdviceHandler(BaseHandler):
    def get(self) -> None:
        plugin = self.get_query_argument("plugin", "").strip()[:MAX_PARAM]
        setting = self.get_query_argument("setting", "").strip()[:MAX_PARAM]
        style = self.get_query_argument("style", "").strip()[:MAX_PARAM]
        if not plugin or not setting:
            return self.fail(400, "Choose a plugin and a setting.")
        try:
            self.finish(self.kb.advice(plugin, setting, style or None))
        except KeyError:
            self.fail(404, "No notes for that plugin and setting yet.")


class AdminBase(BaseHandler):
    """Everything under /admin needs the admin key; with no key set it does not exist."""

    def prepare(self) -> None:
        key = self.application.settings["admin_key"]
        if not key:
            raise tornado.web.HTTPError(404)
        if self.request.path == "/admin":
            return  # the page itself holds nothing secret; its API calls carry the key
        ip = self.request.remote_ip or "?"
        limiter = self.application.settings["admin_failures"]
        if limiter.blocked(ip):
            return self.fail(429, "Too many wrong keys. Try again in a few minutes.")
        given = self.request.headers.get("X-Admin-Key", "")
        if not hmac.compare_digest(given.encode("utf-8"), key.encode("utf-8")):
            limiter.fail(ip)
            return self.fail(401, "Wrong admin key.")


class AdminPageHandler(AdminBase):
    def get(self) -> None:
        try:
            page = ADMIN_HTML.read_bytes()
        except OSError:
            raise tornado.web.HTTPError(500)
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.finish(page)


class AdminNotesHandler(AdminBase):
    def get(self) -> None:
        lib = self.library
        self.finish({"notes": lib.listing(), "errors": lib.kb.errors, "uploads": lib.store is not None,
                     "durable": lib.durable, "store_error": lib.store_error, "max_bytes": MAX_NOTE_BYTES})


class AdminNoteHandler(AdminBase):
    async def put(self, name: str) -> None:
        try:
            text = self.request.body.decode("utf-8")
        except UnicodeDecodeError:
            return self.fail(400, "The note must be UTF-8 text.")
        check_only = self.get_query_argument("check", "") == "1"
        try:
            if check_only:
                entry = self.library.check(name, text)
            else:
                entry = await asyncio.to_thread(self.library.save, name, text)
        except KBError as exc:
            return self.fail(400, str(exc))
        except StoreError:
            return self.fail(503, "The upload store is not available. Try again in a moment.")
        self.finish({"ok": True, "saved": not check_only, "name": name, "plugin": entry.plugin,
                     "setting": entry.setting, "styles": list(entry.styles), "notes": self.library.listing()})

    async def delete(self, name: str) -> None:
        try:
            removed = await asyncio.to_thread(self.library.delete, name)
        except StoreError:
            return self.fail(503, "The upload store is not available. Try again in a moment.")
        if not removed:
            return self.fail(404, "That note was not uploaded, so there is nothing to remove.")
        self.finish({"ok": True, "notes": self.library.listing()})


class NotFoundHandler(BaseHandler):
    def prepare(self) -> None:
        self.fail(404, "Not found.")


def make_app(library: Library, admin_key: str = "") -> tornado.web.Application:
    return tornado.web.Application(
        [
            (r"/", IndexHandler),
            (r"/healthz", HealthHandler),
            (r"/api/menu", MenuHandler),
            (r"/api/advice", AdviceHandler),
            (r"/admin", AdminPageHandler),
            (r"/api/admin/notes", AdminNotesHandler),
            (r"/api/admin/notes/([^/]+)", AdminNoteHandler),
        ],
        default_handler_class=NotFoundHandler,
        library=library,
        admin_key=admin_key,
        admin_failures=FailureLimiter(),
    )
