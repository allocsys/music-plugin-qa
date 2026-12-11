import os
import tempfile
import unittest
from pathlib import Path

from src.kb import KBError
from src.library import MAX_NOTE_BYTES, MAX_UPLOADED, Library
from src.store import DiskStore, PostgresStore, StoreError

KB_DIR = Path(__file__).resolve().parent.parent / "kb"


def note(setting="Feedback", plugin="Delay"):
    return f"---\nplugin: {plugin}\nsetting: {setting}\n---\n## How it works\n- Something.\n"


class StoreContract:
    """Behaviour every store must have."""

    def make(self):
        raise NotImplementedError

    def test_put_all_replace_delete(self):
        store = self.make()
        self.assertEqual(store.all(), {})
        store.put("a.md", "one")
        store.put("b.md", "two")
        store.put("a.md", "three")
        self.assertEqual(store.all(), {"a.md": "three", "b.md": "two"})
        self.assertTrue(store.delete("a.md"))
        self.assertFalse(store.delete("a.md"))
        self.assertEqual(list(store.all()), ["b.md"])


class TestDiskStore(StoreContract, unittest.TestCase):
    def make(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return DiskStore(Path(folder.name) / "notes")  # the folder is created on the first save

    def test_not_durable(self):
        self.assertFalse(self.make().durable)

    def test_unwritable_location_raises_store_error(self):
        with tempfile.NamedTemporaryFile() as f:
            with self.assertRaises(StoreError):
                DiskStore(Path(f.name) / "sub").put("a.md", "x")


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "set TEST_DATABASE_URL to test Postgres")
class TestPostgresStore(StoreContract, unittest.TestCase):
    def make(self):
        store = PostgresStore(os.environ["TEST_DATABASE_URL"], namespace=f"test-{id(self)}")
        self.addCleanup(lambda: [store.delete(n) for n in list(store.all())])
        return store

    def test_namespaces_are_separate(self):
        a = PostgresStore(os.environ["TEST_DATABASE_URL"], "test-ns-a")
        b = PostgresStore(os.environ["TEST_DATABASE_URL"], "test-ns-b")
        self.addCleanup(a.delete, "x.md")
        a.put("x.md", "mine")
        self.assertEqual(b.all(), {})
        self.assertTrue(PostgresStore(os.environ["TEST_DATABASE_URL"], "test-ns-a").durable)

    def test_unreachable_database_raises_store_error(self):
        with self.assertRaises(StoreError):
            PostgresStore("postgresql://nobody@127.0.0.1:1/none").all()


class BrokenStore:
    durable = True

    def all(self):
        raise StoreError("down")

    def put(self, name, text):
        raise StoreError("down")

    def delete(self, name):
        raise StoreError("down")


class TestLibrary(unittest.TestCase):
    def library(self, store=None):
        if store is None:
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            store = DiskStore(folder.name)
        return Library(KB_DIR, store)

    def test_builtin_notes_load_without_a_store(self):
        lib = Library(KB_DIR, None)
        self.assertEqual(len(lib.kb.entries), 9)
        self.assertFalse(lib.durable)
        with self.assertRaisesRegex(KBError, "not enabled"):
            lib.save("a.md", note())

    def test_uploads_are_merged_in_file_name_order(self):
        lib = self.library()
        lib.save("00-first.md", note("Feedback"))
        self.assertEqual(lib.kb.entries[0].file, "00-first.md")
        self.assertEqual(lib.kb.menu()["plugins"][0]["name"], "Delay")
        self.assertEqual(lib.uploaded, {"00-first.md"})

    def test_a_restart_keeps_uploads_in_a_durable_store(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        Library(KB_DIR, DiskStore(folder.name)).save("50-x.md", note())
        self.assertIn("50-x.md", Library(KB_DIR, DiskStore(folder.name)).uploaded)

    def test_limits(self):
        lib = self.library()
        with self.assertRaisesRegex(KBError, "longer"):
            lib.save("big.md", note() + "- x\n" * (MAX_NOTE_BYTES // 4))
        for i in range(MAX_UPLOADED):
            lib.store.put(f"n{i:03d}.md", note(f"S{i}"))
        lib.reload()
        with self.assertRaisesRegex(KBError, "At most"):
            lib.save("one-more.md", note("Other"))
        lib.save("n000.md", note("Replaced"))  # replacing an existing upload is still fine

    def test_a_broken_uploaded_note_is_skipped_and_reported(self):
        lib = self.library()
        lib.store.put("bad.md", "not a note")
        lib.reload()
        self.assertEqual(len(lib.kb.entries), 9)
        self.assertIn("bad.md", lib.kb.errors[0])

    def test_an_unavailable_store_leaves_the_built_in_notes_working(self):
        lib = self.library(BrokenStore())
        self.assertEqual(len(lib.kb.entries), 9)
        self.assertTrue(lib.store_error)
        with self.assertRaises(StoreError):
            lib.save("a.md", note())


if __name__ == "__main__":
    unittest.main()
