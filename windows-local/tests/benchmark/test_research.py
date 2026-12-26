"""Research without a network: which article is taken, and what the model's answer becomes."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import research
from ffdrive.cloud import CloudError


class Wiki:
    """A tiny Wikipedia: pages by name, and a search that offers them in order."""

    def __init__(self, pages, search=(), broken=()):
        self.pages, self.search, self.broken, self.asked = pages, search, list(broken), []

    def __call__(self, base, path, headers):
        self.asked.append(path)
        if self.broken and self.broken.pop(0):
            raise CloudError("slow", "network")
        if "/search/page" in path:
            return {"pages": [dict(title=t, key=t.replace(" ", "_"), description=d) for t, d in self.search]}
        from urllib.parse import parse_qs, urlsplit

        name = parse_qs(urlsplit(path).query)["titles"][0].replace("_", " ")
        return {"query": {"pages": [self.pages.get(name.casefold(), {"title": name, "missing": True})]}}


HOLE = dict(
    title="Black hole",
    extract="A black hole is a body.\n\n== History ==\nJohn Michell.\n\n== References ==\nA long list",
)
MANY = dict(title="Mercury", extract="Mercury may refer to:", pageprops={"disambiguation": ""})
PLANET = dict(title="Mercury (planet)", extract="Mercury is the first planet from the Sun.")


class Article(unittest.TestCase):
    def test_the_name_alone_is_enough(self):
        wiki = Wiki({"black hole": HOLE})
        page = research.article("the topic of black hole.", wiki)
        self.assertEqual((page["title"], page["url"]), ("Black hole", "https://en.wikipedia.org/wiki/Black_hole"))
        self.assertEqual(page["text"], "A black hole is a body.\n[History]\nJohn Michell.")
        self.assertEqual(len(wiki.asked), 1)

    def test_a_shared_name_goes_to_the_best_match(self):
        wiki = Wiki(
            {"mercury": MANY, "mercury (planet)": PLANET},
            [("Mercury", "Topics referred to by the same term"), ("Mercury (planet)", "First planet")],
        )
        self.assertEqual(research.article("Mercury", wiki)["url"], "https://en.wikipedia.org/wiki/Mercury_(planet)")

    def test_words_that_are_no_title_are_searched(self):
        wiki = Wiki({"black hole": HOLE}, [("Black hole", "Object")])
        self.assertEqual(research.article("those black holes in space", wiki)["title"], "Black hole")

    def test_nothing_found_is_said_plainly(self):
        with self.assertRaisesRegex(CloudError, "no article about xyzzy"):
            research.article("xyzzy", Wiki({}))

    def test_a_hiccup_is_tried_again_and_a_long_article_falls_back_to_its_opening(self):
        self.assertEqual(
            research.article("Black hole", Wiki({"black hole": HOLE}, broken=[True]))["title"], "Black hole"
        )
        wiki = Wiki({"black hole": HOLE}, broken=[True, True])
        self.assertEqual(research.article("Black hole", wiki)["title"], "Black hole")
        self.assertIn("exintro=1", wiki.asked[-1])
        with self.assertRaisesRegex(CloudError, "did not answer"):
            research.article("Black hole", Wiki({"black hole": HOLE}, broken=[True] * 9))

    def test_long_articles_are_cut(self):
        self.assertLessEqual(
            len(research.article("Black hole", Wiki({"black hole": dict(HOLE, extract="word " * 9000)}))["text"]),
            research.ROOM,
        )

    def test_the_link_opens_the_article_itself(self):
        self.assertEqual(
            research.link("Neutron star"),
            "https://en.wikipedia.org/w/index.php?title=Special%3ASearch&go=Go&search=Neutron+star",
        )


class Answer(unittest.TestCase):
    def test_speech_and_notes(self):
        self.assertEqual(
            research.digest("SAY: It is dense. Nothing escapes.\n- **Fact one**\n2. Fact two\n\nNotes:\n• Fact three"),
            ("It is dense. Nothing escapes.", ["Fact one", "Fact two", "Fact three"]),
        )
        self.assertEqual(research.digest("")[0], "")

    def test_how_a_note_looks(self):
        self.assertEqual(research.notes("Black hole (Wikipedia)", ["A", "B"]), "Black hole (Wikipedia)\n• A\n• B")

    def test_page_text_loses_credentials(self):
        text = research.safe("Welcome\nYour password is 1234 hunter\nPrices start at 20")
        self.assertNotIn("hunter", text)
        self.assertIn("Prices start at 20", text)


if __name__ == "__main__":
    unittest.main()
