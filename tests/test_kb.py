import tempfile
import unittest
from pathlib import Path

from src.kb import KBError, KnowledgeBase, parse_entry

SAMPLE = """---
plugin: EQ
setting: Low cut
kind: preset
title: My presets
---
## How it works
- Removes the lows.
## Starting point
Vocals: 100 Hz
## Watch out
- Do not overdo it.
## Style: Hip-hop
- Keep the 808 unfiltered.
## Style: Rock
- Guitars 80 Hz.
## Unknown heading
- ignored
"""

OTHER = """---
plugin: EQ
setting: low cut
title: Tutorial notes
kind: tutorial
---
## How it works
- A second source.
## Style: hip-hop
- Hats at 300 Hz.
"""


class TestCharts(unittest.TestCase):
    HEAD = "---\nplugin: EQ\nsetting: S\n---\n## How it works\n- x\n"

    def test_style_chart_wins_and_general_is_the_fallback(self):
        text = self.HEAD + ("## Style: Pop\n- p\n## Style: Rock\n- r\n"
                            "## Chart\n- highpass freq=90 slope=12\n## Chart: pop\n- shelf freq=10000 gain=2\n")
        kb = KnowledgeBase([parse_entry(text, "a.md")])
        pop = kb.advice("EQ", "S", "Pop")["chart"]
        self.assertEqual((pop["style"], pop["shapes"][0]["type"], pop["source"]), ("Pop", "shelf", 1))
        rock = kb.advice("EQ", "S", "Rock")["chart"]
        self.assertEqual((rock["style"], rock["shapes"][0]["type"]), (None, "highpass"))

    def test_no_chart_lines_means_no_chart(self):
        kb = KnowledgeBase([parse_entry(self.HEAD, "a.md")])
        self.assertIsNone(kb.advice("EQ", "S")["chart"])

    def test_bad_chart_lines_are_refused(self):
        for line in ("wobble freq=1", "highpass freq=90", "highpass freq=abc slope=12", "highpass freq=nan slope=12",
                     "bell freq=300 gain=99 q=1", "comp ratio=4 reduction=3\n- comp ratio=2 reduction=3"):
            with self.subTest(line=line), self.assertRaises(KBError):
                parse_entry(f"{self.HEAD}## Chart\n- {line}\n", "a.md")

    def test_built_in_notes_have_a_chart_for_every_style_where_one_applies(self):
        kb = KnowledgeBase.load(Path(__file__).resolve().parent.parent / "kb")
        self.assertEqual(kb.errors, [])
        for plugin in kb.menu()["plugins"]:
            for setting in plugin["settings"]:
                if setting["name"].startswith("Mix"):
                    continue  # a send level has no curve to draw
                for style in setting["styles"]:
                    chart = kb.advice(plugin["name"], setting["name"], style)["chart"]
                    self.assertEqual(chart["style"], style, setting["name"])


class TestParse(unittest.TestCase):
    def test_parses_sections_and_styles(self):
        e = parse_entry(SAMPLE, "a.md")
        self.assertEqual((e.plugin, e.setting, e.kind, e.title), ("EQ", "Low cut", "preset", "My presets"))
        self.assertEqual(e.how, ["Removes the lows."])
        self.assertEqual(e.start, ["Vocals: 100 Hz"])  # the dash is optional
        self.assertEqual(list(e.styles), ["Hip-hop", "Rock"])

    def test_windows_line_endings(self):
        e = parse_entry(SAMPLE.replace("\n", "\r\n"), "a.md")
        self.assertEqual(e.how, ["Removes the lows."])

    def test_bad_files_are_refused_with_the_file_name(self):
        bad = {
            "no front matter": "## How it works\n- x\n",
            "missing setting": "---\nplugin: EQ\n---\n## How it works\n- x\n",
            "bad kind": "---\nplugin: EQ\nsetting: S\nkind: video\n---\n## How it works\n- x\n",
            "no colon": "---\nplugin EQ\nsetting: S\n---\n## How it works\n- x\n",
            "empty": "---\nplugin: EQ\nsetting: S\n---\nJust text, no headings.\n",
        }
        for name, text in bad.items():
            with self.subTest(name), self.assertRaisesRegex(KBError, "bad.md"):
                parse_entry(text, "bad.md")

    def test_title_defaults_to_the_file_name(self):
        e = parse_entry("---\nplugin: EQ\nsetting: S\n---\n## How it works\n- x\n", "my-note.md")
        self.assertEqual((e.title, e.kind), ("my-note", "note"))


class TestKnowledgeBase(unittest.TestCase):
    def kb(self):
        return KnowledgeBase([parse_entry(SAMPLE, "a.md"), parse_entry(OTHER, "b.md")])

    def test_menu_merges_sources_for_the_same_setting(self):
        menu = self.kb().menu()
        self.assertEqual(len(menu["plugins"]), 1)
        self.assertEqual(menu["plugins"][0]["settings"], [{"name": "Low cut", "styles": ["Hip-hop", "Rock"]}])

    def test_advice_is_case_insensitive_and_numbers_the_sources(self):
        a = self.kb().advice("eq", "LOW CUT", "HIP-HOP")
        self.assertEqual((a["plugin"], a["setting"], a["style"], a["style_found"]), ("EQ", "Low cut", "Hip-hop", True))
        self.assertEqual([p["text"] for p in a["style_points"]], ["Keep the 808 unfiltered.", "Hats at 300 Hz."])
        self.assertEqual([p["source"] for p in a["style_points"]], [1, 2])
        self.assertEqual([s["title"] for s in a["sources"]], ["My presets", "Tutorial notes"])
        self.assertEqual(a["sources"][0]["label"], "Preset")
        self.assertEqual([p["source"] for p in a["how"]], [1, 2])

    def test_without_a_style_only_general_guidance(self):
        a = self.kb().advice("EQ", "Low cut")
        self.assertEqual((a["style"], a["style_found"], a["style_points"]), (None, False, []))
        self.assertEqual(len(a["how"]), 2)

    def test_unknown_style_falls_back_and_says_so(self):
        a = self.kb().advice("EQ", "Low cut", "Jazz")
        self.assertFalse(a["style_found"])
        self.assertEqual(a["style_requested"], "Jazz")
        self.assertTrue(a["how"])

    def test_only_sources_that_contributed_are_listed(self):
        a = self.kb().advice("EQ", "Low cut", "Rock")
        self.assertEqual([s["file"] for s in a["sources"]], ["a.md", "b.md"])  # both give general points
        only = KnowledgeBase([parse_entry(SAMPLE, "a.md")]).advice("EQ", "Low cut")
        self.assertEqual(len(only["sources"]), 1)

    def test_unknown_plugin_or_setting(self):
        for args in (("Reverb", "Low cut"), ("EQ", "Nope")):
            with self.assertRaises(KeyError):
                self.kb().advice(*args)

    def test_load_skips_bad_files_and_reports_them(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "01-good.md").write_text(SAMPLE, encoding="utf-8")
            Path(folder, "02-bad.md").write_text("no front matter", encoding="utf-8")
            Path(folder, "notes.txt").write_text("ignored", encoding="utf-8")
            kb = KnowledgeBase.load(folder)
        self.assertEqual([e.file for e in kb.entries], ["01-good.md"])
        self.assertEqual(len(kb.errors), 1)
        self.assertIn("02-bad.md", kb.errors[0])

    def test_empty_or_missing_folder_is_an_empty_base(self):
        self.assertEqual(KnowledgeBase.load("/nonexistent-folder").entries, [])


class TestSampleKnowledgeBase(unittest.TestCase):
    """The sample files shipped in kb/ must all load and be complete."""

    def setUp(self):
        self.kb = KnowledgeBase.load(Path(__file__).resolve().parent.parent / "kb")

    def test_all_files_load(self):
        self.assertEqual(self.kb.errors, [])
        self.assertGreaterEqual(len(self.kb.entries), 9)

    def test_every_menu_choice_has_guidance_and_styles(self):
        plugins = self.kb.menu()["plugins"]
        self.assertEqual([p["name"] for p in plugins], ["EQ", "Compressor", "Reverb"])
        for p in plugins:
            for s in p["settings"]:
                with self.subTest(plugin=p["name"], setting=s["name"]):
                    self.assertGreaterEqual(len(s["styles"]), 3)
                    a = self.kb.advice(p["name"], s["name"], s["styles"][0])
                    self.assertTrue(a["how"] and a["start"] and a["avoid"] and a["style_found"])


if __name__ == "__main__":
    unittest.main()
