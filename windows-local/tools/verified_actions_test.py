"""No input, no network. Test the app's preconditions for sending, saving and selecting songs."""

import sys, unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdrive import media, selfmail, downloads, uia, router


class VerifiedActions(unittest.TestCase):
    def test_draft(self):
        url = "https://mail.google.com/mail/u/0/?fs=1&to=test@gmail.com&su=Check&body=Hello&tf=cm"

        def entry(role, title):
            return dict(role=role, title=title, enabled=True, layer="document")

        items = [
            entry("AXTextArea", "Compose Mail - test@gmail.com - Gmail"),
            entry("AXStaticText", "Check"),
            entry("AXStaticText", "Name (test@gmail.com)"),
            entry("AXTextField", "Subject"),
            entry("AXTextField", "Message Body"),
            entry("AXStaticText", "Hello"),
            entry("AXButton", "Send (Ctrl-Enter)"),
        ]

        def inspect(win, visit, **kw):
            for e in items:
                visit(e, e["title"])
            return [], items, False

        with (
            patch.object(media, "address", return_value=url) as address,
            patch.object(uia, "inspect", side_effect=inspect),
            patch.object(uia, "prop", side_effect=lambda t, k: {"Subject": "Check", "Message Body": "Hello"}[t]),
        ):
            self.assertTrue(selfmail.inspect_draft(None, "Check"))
            for bad in [
                url + "&cc=other@gmail.com",
                url.replace("mail.google.com", "example.org"),
                url.replace("test@", "other@"),
                url.replace("Hello", "Goodbye"),
            ]:
                address.return_value = bad
                self.assertFalse(selfmail.inspect_draft(None, "Check"))
            address.return_value = url
            items.append(entry("AXStaticText", "another recipient"))
            self.assertFalse(selfmail.inspect_draft(None, "Check"))

    def test_native_save_is_scoped(self):
        def row(name, id):
            return dict(
                layer="dialog",
                role="AXButton",
                enabled=True,
                title="Save",
                parent_row=(f"What do you want to do with {name}?", id),
            )

        rows = [row("a.zip", 1), row("b.zip", 2)]
        with patch.object(uia, "inspect", return_value=([], rows, False)):
            self.assertEqual(downloads.save_button(None, Path("b.zip")), rows[1])
            rows.append(row("b.zip", 3))
            self.assertIsNone(downloads.save_button(None, Path("b.zip")))
        for bad in ["../x.zip", "test.exe", "test.cmd", "x.zip:foo", "a.ps1"]:
            self.assertFalse(downloads.named_path(bad))

    def test_auto_default(self):
        r = router.Router(Mock(), lambda: False, True)
        self.assertFalse(r.auto_verified)
        self.assertEqual(r.run(router.parse("Save pending Edge download a.zip"))["status"], "failed")

    def test_selected_row(self):
        def e(role, title, y):
            return dict(layer="document", role=role, title=title, enabled=True, rect=(250, y, 40, 30))

        rows = [
            dict(e("AXTab", "Songs", 150), selected=True),
            e("AXStaticText", "Songs", 200),
            e("AXButton", "Play Example - Narrator", 300),
        ]
        self.assertEqual(media.result(rows, "Example", (0, 0, 900, 800), identity=True)[2], "Narrator")
        self.assertIsNone(media.result(rows, "Example by Other", (0, 0, 900, 800)))
        rows[0]["selected"] = False
        self.assertIsNone(media.result(rows, "Example", (0, 0, 900, 800)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
