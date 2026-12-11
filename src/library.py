"""The notes the app answers from: the files in kb/ plus any notes uploaded on /admin.

An uploaded note with the same file name as a built-in one replaces it; deleting the
upload brings the built-in one back.
"""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

from .kb import KBError, KnowledgeBase, parse_entry
from .store import StoreError

log = logging.getLogger(__name__)

NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}\.md$")
MAX_NOTE_BYTES = 20_000
MAX_UPLOADED = 100


class Library:
    def __init__(self, base_dir: str | Path, store=None):
        self.base_dir = Path(base_dir)
        self.store = store
        self.kb = KnowledgeBase()
        self.builtin: set[str] = set()
        self.uploaded: set[str] = set()
        self.store_error: str | None = None
        self._lock = threading.Lock()
        self.reload()

    @property
    def durable(self) -> bool:
        return bool(self.store and getattr(self.store, "durable", False))

    def reload(self) -> None:
        """Rebuild the knowledge base from the folder and the store."""
        with self._lock:
            base = KnowledgeBase.load(self.base_dir)
            entries = {e.file: e for e in base.entries}
            errors = list(base.errors)
            self.builtin = set(entries)
            self.uploaded, self.store_error = set(), None
            if self.store is not None:
                try:
                    stored = self.store.all()
                except StoreError as exc:
                    self.store_error = "The upload store is not available."
                    log.error("Could not read uploaded notes: %s", exc)
                    stored = {}
                for name, text in stored.items():
                    try:
                        entries[name] = parse_entry(text, name)
                        self.uploaded.add(name)
                    except KBError as exc:
                        errors.append(str(exc))
            self.kb = KnowledgeBase([entries[n] for n in sorted(entries)], errors)

    def check(self, name: str, text: str):
        """Validate a note without saving it. Raises KBError (the message is for the admin)."""
        if not NAME_PATTERN.match(name or ""):
            raise KBError("The file name must be lowercase letters, digits, dots, dashes or underscores, "
                          "start with a letter or digit and end in .md (for example 10-eq-shelves.md).")
        if len(text.encode("utf-8")) > MAX_NOTE_BYTES:
            raise KBError(f"{name}: the note is longer than {MAX_NOTE_BYTES // 1000} KB.")
        return parse_entry(text, name)

    def save(self, name: str, text: str):
        entry = self.check(name, text)
        if self.store is None:
            raise KBError("Uploads are not enabled on this server.")
        if name not in self.uploaded and len(self.uploaded) >= MAX_UPLOADED:
            raise KBError(f"At most {MAX_UPLOADED} uploaded notes are kept. Delete one first.")
        self.store.put(name, text)
        self.reload()
        return entry

    def delete(self, name: str) -> bool:
        if self.store is None or not NAME_PATTERN.match(name or ""):
            return False
        removed = self.store.delete(name)
        self.reload()
        return removed

    def listing(self) -> list[dict]:
        rows = [{"name": e.file, "plugin": e.plugin, "setting": e.setting, "kind": e.kind, "title": e.title,
                 "builtin": e.file in self.builtin, "uploaded": e.file in self.uploaded}
                for e in self.kb.entries]
        return rows
