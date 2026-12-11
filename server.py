"""Start the app: python server.py

PORT          port to listen on (default 10000, what Render expects)
KB_DIR        folder with the knowledge base files (default kb)
ADMIN_KEY     turns on /admin, where notes can be uploaded; empty leaves it off
DATABASE_URL  Postgres where uploaded notes are kept for good; without it they go to
              NOTES_DIR (default data/notes), which free Render wipes on every restart
NOTES_NAMESPACE  name that separates this app's notes in a shared database (default plugin-guide)
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from tornado.httpserver import HTTPServer

from src.library import Library
from src.store import DiskStore, PostgresStore
from src.webapp import make_app

log = logging.getLogger("server")


async def serve() -> None:
    port = int(os.environ.get("PORT", "10000"))
    admin_key = os.environ.get("ADMIN_KEY", "").strip()
    store = None
    if admin_key:
        database_url = os.environ.get("DATABASE_URL", "").strip()
        if database_url:
            store = PostgresStore(database_url, os.environ.get("NOTES_NAMESPACE", "plugin-guide"))
        else:
            store = DiskStore(os.environ.get("NOTES_DIR", "data/notes"))
            log.warning("No DATABASE_URL: uploaded notes are lost when this service restarts.")
    library = await asyncio.to_thread(Library, Path(os.environ.get("KB_DIR", "kb")), store)
    if not library.kb.entries:
        log.warning("The knowledge base is empty: add .md files to the kb folder.")
    # xheaders makes the client address the real visitor behind Render's proxy
    server = HTTPServer(make_app(library, admin_key), xheaders=True)
    server.listen(port, address="0.0.0.0")
    log.info("Music plugin Q&A on port %d with %d source(s); admin %s.", port, len(library.kb.entries),
             "on" if admin_key else "off")
    await asyncio.Event().wait()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(serve())
