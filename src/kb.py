"""The knowledge base: the client's own notes, presets and tutorials.

Each file in kb/ is one source about one plugin setting. It starts with a few
lines of front matter, then sections:

    ---
    plugin: EQ
    setting: Low cut (high-pass)
    kind: note            (note, preset or tutorial)
    title: Production notes: high-pass filtering
    ---
    ## How it works       what the setting does
    ## Starting point     general values to start from
    ## Watch out          mistakes and checks
    ## Style: Hip-hop     values for one musical style (any number of these)
    ## Chart              optional numbers to draw, see charts.py
    ## Chart: Hip-hop     the same for one style

Every line under a text heading is one point (a leading "- " is optional).

Nothing is generated: advice is assembled from these files only, and each point
keeps the number of the source it came from.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from .charts import parse_chart

log = logging.getLogger(__name__)

KINDS = ("note", "preset", "tutorial")
KIND_LABELS = {"note": "Note", "preset": "Preset", "tutorial": "Tutorial"}
FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
HEADING = re.compile(r"^##[ \t]+(.+?)[ \t]*$")
SECTION_KEYS = {"how it works": "how", "starting point": "start", "watch out": "avoid"}
MAX_LINE = 600


class KBError(ValueError):
    """A knowledge base file that cannot be used; the message names the file."""


@dataclass
class Entry:
    plugin: str
    setting: str
    kind: str
    title: str
    file: str
    how: list[str] = field(default_factory=list)
    start: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    styles: dict[str, list[str]] = field(default_factory=dict)  # style name -> points
    charts: dict[str, list[dict]] = field(default_factory=dict)  # casefolded style ("" = general) -> shapes

    def source(self) -> dict:
        return {"kind": self.kind, "label": KIND_LABELS[self.kind], "title": self.title, "file": self.file}


def _points(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        text = line.strip()
        if text[:2] in ("- ", "* "):
            text = text[2:].strip()
        if text:
            out.append(text[:MAX_LINE])
    return out


def parse_entry(text: str, file: str) -> Entry:
    """One file -> an Entry. Raises KBError."""
    match = FRONT_MATTER.match(text.replace("\r\n", "\n"))
    if not match:
        raise KBError(f"{file}: the file must start with a front matter block between --- lines")
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise KBError(f"{file}: front matter line without a colon: {line!r}")
        meta[key.strip().lower()] = value.strip()
    plugin, setting = meta.get("plugin", ""), meta.get("setting", "")
    if not plugin or not setting:
        raise KBError(f"{file}: front matter needs plugin and setting")
    kind = (meta.get("kind") or "note").lower()
    if kind not in KINDS:
        raise KBError(f"{file}: kind must be one of {', '.join(KINDS)}")
    entry = Entry(plugin=plugin, setting=setting, kind=kind, title=meta.get("title") or Path(file).stem, file=file)

    body = text.replace("\r\n", "\n")[match.end():]
    target: list[str] | None = None
    raw: dict[str, list[str]] = {"how": [], "start": [], "avoid": []}
    styles: dict[str, list[str]] = {}
    charts: dict[str, list[str]] = {}
    for line in body.splitlines():
        heading = HEADING.match(line)
        if heading:
            name = heading.group(1)
            key = SECTION_KEYS.get(name.casefold())
            if key:
                target = raw[key]
            elif name.casefold().startswith("style:") and name[6:].strip():
                target = styles.setdefault(name[6:].strip(), [])
            elif name.casefold() == "chart":
                target = charts.setdefault("", [])
            elif name.casefold().startswith("chart:") and name[6:].strip():
                target = charts.setdefault(name[6:].strip().casefold(), [])
            else:
                target = None
        elif target is not None:
            target.append(line)
    entry.how, entry.start, entry.avoid = (_points(raw[k]) for k in ("how", "start", "avoid"))
    entry.styles = {name: points for name, lines in styles.items() if (points := _points(lines))}
    if not (entry.how or entry.start or entry.avoid or entry.styles):
        raise KBError(f"{file}: no content under any known heading")
    for style, lines in charts.items():
        try:
            if shapes := parse_chart(_points(lines)):
                entry.charts[style] = shapes
        except ValueError as exc:
            raise KBError(f"{file}: {exc}") from None
    return entry


class KnowledgeBase:
    def __init__(self, entries: list[Entry] | None = None, errors: list[str] | None = None):
        self.entries: list[Entry] = list(entries or [])
        self.errors: list[str] = list(errors or [])

    @classmethod
    def load(cls, folder: str | Path) -> KnowledgeBase:
        """Read every .md file in `folder` (sorted by name). A bad file is skipped and noted."""
        entries, errors = [], []
        for path in sorted(Path(folder).glob("*.md")):
            try:
                entries.append(parse_entry(path.read_text(encoding="utf-8"), path.name))
            except (KBError, OSError, UnicodeDecodeError) as exc:
                log.warning("Skipped knowledge base file: %s", exc)
                errors.append(str(exc))
        log.info("Knowledge base: %d source(s) loaded, %d skipped.", len(entries), len(errors))
        return cls(entries, errors)

    # -- menus -------------------------------------------------------------
    def menu(self) -> dict:
        """The plugins, their settings and the styles that have a note for each setting."""
        # Names match without regard to case (as advice() does); the first spelling is shown.
        plugins: dict[str, dict] = {}
        for e in self.entries:
            plugin = plugins.setdefault(e.plugin.casefold(), {"name": e.plugin, "settings": {}})
            setting = plugin["settings"].setdefault(e.setting.casefold(), {"name": e.setting, "styles": []})
            for name in e.styles:
                if name.casefold() not in (s.casefold() for s in setting["styles"]):
                    setting["styles"].append(name)
        return {"plugins": [{"name": p["name"], "settings": list(p["settings"].values())}
                            for p in plugins.values()]}

    # -- advice ------------------------------------------------------------
    def advice(self, plugin: str, setting: str, style: str | None = None) -> dict:
        """Guidance for one plugin setting, optionally for one style. Raises KeyError.

        Each point carries `source`, the 1-based number in the `sources` list."""
        found = [e for e in self.entries
                 if e.plugin.casefold() == plugin.casefold() and e.setting.casefold() == setting.casefold()]
        if not found:
            raise KeyError(f"{plugin} / {setting}")
        wanted = (style or "").strip().casefold()
        used: list[Entry] = []

        def number(entry: Entry) -> int:
            if entry not in used:
                used.append(entry)
            return used.index(entry) + 1

        def collect(attr: str) -> list[dict]:
            return [{"text": t, "source": number(e)} for e in found for t in getattr(e, attr)]

        style_name, style_points = None, []
        if wanted:
            for e in found:
                for name, points in e.styles.items():
                    if name.casefold() == wanted:
                        style_name = style_name or name
                        style_points += [{"text": t, "source": number(e)} for t in points]
        result = {
            "plugin": found[0].plugin,
            "setting": found[0].setting,
            "style": style_name,
            "style_requested": (style or "").strip() or None,
            "style_found": bool(style_points),
            "how": collect("how"),
            "start": collect("start"),
            "style_points": style_points,
            "avoid": collect("avoid"),
        }
        # The style's own chart wins over the general one; the first source that has one is used.
        result["chart"] = None
        for key, label in ((wanted, style_name), ("", None)):
            entry = next((e for e in found if key in e.charts), None)
            if entry and result["chart"] is None:
                result["chart"] = {"shapes": entry.charts[key], "style": label, "source": number(entry)}
        result["sources"] = [e.source() for e in used]
        return result
