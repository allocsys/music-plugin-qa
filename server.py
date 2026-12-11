"""Start the app: python server.py

PORT       port to listen on (default 10000, what Render expects)
KB_DIR     folder with the knowledge base files (default kb)
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from tornado.httpserver import HTTPServer

from src.kb import KnowledgeBase
from src.webapp import make_app

log = logging.getLogger("server")


async def serve() -> None:
    port = int(os.environ.get("PORT", "10000"))
    kb = KnowledgeBase.load(Path(os.environ.get("KB_DIR", "kb")))
    if not kb.entries:
        log.warning("The knowledge base is empty: add .md files to the kb folder.")
    server = HTTPServer(make_app(kb))
    server.listen(port, address="0.0.0.0")
    log.info("Music plugin Q&A on port %d with %d source(s).", port, len(kb.entries))
    await asyncio.Event().wait()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(serve())
