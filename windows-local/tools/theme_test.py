"""Local, input-free Qt checks for the Freefall Windows theme."""
import unittest
from unittest.mock import patch
from theme_preview import Preview, ROOT
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QColor, QFontInfo
from ffdesk import theme as ui


class ThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_contrast(self):
        ratios = []
        for dark in (False, True):
            t = ui.Theme(dark)
            o = t.ob
            pairs = [(fg, bg) for fg in (o.ink, o.ink2, o.accentText)
                     for bg in (o.surface, o.card, o.cardOn)]
            pairs.extend([(o.ok, o.card), (o.ok, o.surface), (o.actionText, o.action)])
            self.assertEqual(len(pairs), 12)
            pairs.extend((o.heroInk, QColor(stop)) for stop in t.sky)
            for bg in (t.p.surface, t.p.surfaceSunken):
                pairs.extend((t.ink(role, bg), bg) for role in
                             ("ink", "ink2", "ink3", "landed", "hold", "cutaway", "canopy", "sky"))
            for a, b in pairs:
                ratios.append(ui.contrast(a, b))
                self.assertGreaterEqual(ratios[-1], 4.5, (dark, a.name(), b.name()))
        print(f"{len(ratios)} text pairs, minimum {min(ratios):.3f}:1")

    def test_fonts(self):
        for role, (size, weight) in ui.TYPE.items():
            f = ui.font(role)
            self.assertEqual(f.weight(), weight)
            self.assertTrue(abs(QFontInfo(f).pixelSize() - size) <= .5)
        print("Resolved fonts", QFontInfo(ui.font("body")).family(),
              QFontInfo(ui.font("mono")).family())

    def test_motion(self):
        for name in ui.SPRINGS:
            self.assertAlmostEqual(ui.spring(name, 0), 0)
            self.assertAlmostEqual(ui.spring(name, 3), 1)
            self.assertEqual(ui.spring(name, .2, True), 1)
        self.assertEqual(ui.arc_lift(1000), 110)
        self.assertAlmostEqual(ui.flight_duration(1800, "fast"), .2)
        self.assertAlmostEqual(ui.flight_duration(0), .16)
        self.assertGreater(ui.flight_duration(1800, "slow"), 1)

    def test_live_preferences(self):
        with patch.object(ui, "preferences", return_value=(False, False, False, False)) as read:
            t = ui.Theme()
            changes = []
            t.changed.connect(lambda: changes.append(t.dark))
            self.assertEqual(t.p.canopy.name(), "#ff6233")
            read.return_value = (True, True, True, False)
            t.timer.timeout.emit()
            t.timer.timeout.emit()
            self.assertEqual(changes, [True])
            self.assertTrue(t.solid and t.reduce)
            self.assertEqual(t.p.canopy.name(), "#ff7246")
            self.assertAlmostEqual(t.p.canopySoft.alphaF(), .16, places=4)

    def test_controls(self):
        ui.AccessibilityLog.entries.clear()
        ui.AccessibilityLog.recording = True
        w = Preview(ui.Theme(False))
        ui.AccessibilityLog.recording = False
        self.assertTrue(ui.AccessibilityLog.entries)
        self.assertTrue(all(name and (hint or not control)
                            for name, hint, control in ui.AccessibilityLog.entries))
        w.cards.button(1).click()
        self.assertEqual(w.cards.checkedId(), 1)
        self.assertFalse(w.cards.button(0).isChecked())
        w.voice.click()
        self.assertIn("Off", w.voice.accessibleName())
        w.scope.group.button(1).click()
        self.assertEqual(w.scope.group.checkedId(), 1)
        for b in w.findChildren(ui.OBControl):
            self.assertTrue(w.rect().contains(b.mapTo(w, b.rect().bottomRight())))
        w.close()

    def test_native_affinity_and_fallback(self):
        t = ui.Theme()
        for popover in (True, False):
            w = ui.FloatingSurface(t, popover)
            w.resize(360, 240)
            w.restyle()
            self.assertTrue(ui.protect(w).value)
            print("Acrylic" if popover else "Mica", "accepted" if w.material else "solid")
            with patch.dict("os.environ", FREEFALL_SOLID="1"):
                t.refresh()
                self.assertFalse(w.material)
            t.refresh()
            w.close()

    def test_swift_tokens(self):
        import re
        src = ROOT.parent / "freefall-upstream" / "app" / "Sources"
        if not src.exists():
            self.skipTest("Mac checkout unavailable")
        for path, table, pattern in [
            ("FreefallClient/UI/Theme.swift", ui.PALETTE,
             r"let (\w+) = dynamic\(0x(\w+), 0x(\w+)"),
            ("FreefallApp/OnboardingStyle.swift", ui.OB,
             r"let (\w+)Hex = Pair\(light: 0x(\w+), dark: 0x(\w+)")]:
            matches = re.findall(pattern, (src / path).read_text("utf8"))
            self.assertEqual(len(matches), len(table) - int(table is ui.PALETTE))
            for key, light, dark in matches:
                self.assertEqual(table[key][:2], ("#" + light, "#" + dark))


if __name__ == "__main__":
    unittest.main(verbosity=2)
