"""The web app: a page with menus, and a small JSON API over the knowledge base.

Routes:
  GET /                the page
  GET /healthz         liveness probe
  GET /api/menu        plugins, settings and styles
  GET /api/advice      ?plugin=EQ&setting=Low+cut+(high-pass)&style=Hip-hop (style optional)
"""
from __future__ import annotations

from pathlib import Path

import tornado.web

from .kb import KnowledgeBase

INDEX_HTML = Path(__file__).resolve().parent.parent / "web" / "index.html"
MAX_PARAM = 100


class BaseHandler(tornado.web.RequestHandler):
    @property
    def kb(self) -> KnowledgeBase:
        return self.application.settings["kb"]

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


class NotFoundHandler(BaseHandler):
    def prepare(self) -> None:
        self.fail(404, "Not found.")


def make_app(kb: KnowledgeBase) -> tornado.web.Application:
    return tornado.web.Application(
        [
            (r"/", IndexHandler),
            (r"/healthz", HealthHandler),
            (r"/api/menu", MenuHandler),
            (r"/api/advice", AdviceHandler),
        ],
        default_handler_class=NotFoundHandler,
        kb=kb,
    )
