"""Chart lines in a note: the few numbers needed to draw a setting.

Under "## Chart" (general) or "## Chart: <style>", one shape per line:

    highpass freq=90 slope=12        EQ curve (Hz, dB per octave)
    bell freq=300 gain=-2.5 q=1.4    EQ curve (Hz, dB, Q)
    shelf freq=11000 gain=2          EQ curve, high shelf (Hz, dB)
    comp ratio=4 reduction=6         compressor curve (ratio, dB of gain reduction on peaks)
    envelope attack=15 release=90    gain reduction over time (ms)
    reverb predelay=30 time=1.5      reverb tail (ms, s)

EQ shapes can share one chart; any other kind is one line.
"""
from __future__ import annotations

# shape -> (family, {parameter: (lowest, highest)})
SHAPES = {
    "highpass": ("eq", {"freq": (10, 20000), "slope": (6, 96)}),
    "bell": ("eq", {"freq": (10, 20000), "gain": (-24, 24), "q": (0.1, 20)}),
    "shelf": ("eq", {"freq": (10, 20000), "gain": (-24, 24)}),
    "comp": ("comp", {"ratio": (1, 20), "reduction": (0.5, 24)}),
    "envelope": ("envelope", {"attack": (0.1, 500), "release": (1, 3000)}),
    "reverb": ("reverb", {"predelay": (0, 500), "time": (0.1, 20)}),
}
MAX_SHAPES = 4


def parse_chart(lines: list[str]) -> list[dict]:
    """The lines of one chart section -> shapes. Raises ValueError with a message for the admin."""
    shapes: list[dict] = []
    for line in lines:
        words = line.split()
        name = words[0].lower()
        if name not in SHAPES:
            raise ValueError(f"unknown chart shape {words[0]!r} (use {', '.join(SHAPES)})")
        family, limits = SHAPES[name]
        shape: dict = {"type": name}
        for word in words[1:]:
            key, _, value = word.partition("=")
            if key not in limits:
                raise ValueError(f"{name}: unknown value {word!r}")
            try:
                number = float(value)
            except ValueError:
                raise ValueError(f"{name}: {key} must be a number") from None
            low, high = limits[key]
            if not low <= number <= high:  # also refuses nan
                raise ValueError(f"{name}: {key} must be between {low} and {high}")
            shape[key] = number
        missing = [k for k in limits if k not in shape]
        if missing:
            raise ValueError(f"{name}: missing {', '.join(missing)}")
        if shapes and (family != "eq" or SHAPES[shapes[0]["type"]][0] != "eq"):
            raise ValueError("only EQ shapes can share a chart")
        shapes.append(shape)
    if len(shapes) > MAX_SHAPES:
        raise ValueError(f"at most {MAX_SHAPES} shapes per chart")
    return shapes
