import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdrive import media as m, router

for q in [
    "rock and roll",
    "காதல் வளர்த்தேன்",
    "Stayin' Alive by Bee Gees",
    "Kadhal Valarthen",
    "Shape of You",
    "Blinding Lights",
]:
    assert router.parse("play " + q).play == q
    print("PASS route", q)
q = "stayin alive by Bee Gees"
assert not m.matches("stayin alive", "Alive", "Pearl Jam")
assert not m.matches(q, "Stayin' Alive", "Wrong")
assert m.matches(q, "Stayin’ Alive", "Bee Gees")
assert m.matches("காதல்", "காதல்") and not m.matches("காதல்", "கதல்")
assert m.matches("kadhal valarthen", "kadal valarthen")
print("PASS identity x5")
win = SimpleNamespace(hwnd=7, exe="msedge.exe", title="YouTube Music", rect=(0, 0, 1200, 900))


def entry(title, y, role="AXLink"):
    return dict(title=title, role=role, rect=(200, y, 40, 30), layer="document", enabled=True)


page = [
    dict(entry("Songs", 200, "AXTab"), selected=True),
    dict(entry("Song", 310, "AXStaticText"), rect=(260, 310, 40, 20)),
    entry("Play Stayin’ Alive - Bee Gees", 300, "AXButton"),
]
assert m.matches(q, 'Stayin\' Alive (From "Saturday Night Fever" Soundtrack)', "Bee Gees")
assert not m.result(page[:-1] + [dict(page[-1], rect=(800, 300, 40, 30))], q, win.rect)
assert not m.result(page[:-1] + [entry("Play", 820, "AXButton")], q, win.rect)
assert not m.result(page, "unknown", win.rect)
assert not m.result([dict(e, layer=None) for e in page], q, win.rect)
print("PASS player bar, nonexistent, chrome")
