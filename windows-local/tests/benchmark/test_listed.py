"""Working from the list of controls, with a made-up window and a made-up model. No desktop, no network.

app/brain/python/python.exe -B tests/benchmark/test_listed.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import listed as L

BUTTON, CHECK, COMBO, EDIT, LINK, IMAGE, ROW, TAB, TEXT, GROUP, DATA, DOC, PANE = (
    50000,
    50002,
    50003,
    50004,
    50005,
    50006,
    50007,
    50019,
    50020,
    50026,
    50029,
    50030,
    50033,
)


def control(title, kind, x=100, y=100, w=200, h=30, **more):
    return dict(
        dict(
            title=title,
            kind=kind,
            rect=(x, y, w, h),
            enabled=True,
            selected=False,
            value="",
            togglable=False,
            toggle=2,
            focused=False,
            expanded=3,
            readonly=True,
        ),
        **more,
    )


def names(rows):
    return [f"{L.KIND[r['kind']]} {r['title']}" for r in rows]


class Heard(unittest.TestCase):
    CHATS = [
        control("Search", L.EDIT, 10, 10),
        *(
            control(f"{name} 6:40 pm hello", L.ROW, 10, 60 + 50 * n, 300, 48)
            for n, name in enumerate(("Me", "Asha", "Trainers", "Omar"))
        ),
    ]

    def test_the_third_chat_is_counted_here(self):
        for said in ("mute the third chart", "I want you to mute the 3rd group.", "open the third WhatsApp chat"):
            self.assertIn(
                "the " + said.split("the ")[1].split()[0] + ' line of the list is "Trainers 6:40 pm hello" #4',
                L.misheard(said, self.CHATS)[-1],
                said,
            )
        self.assertEqual(
            L.nth("open the ninth chat", self.CHATS)
            + L.nth("the third way", self.CHATS)
            + L.nth("the third chat", self.CHATS[:3]),
            "",
        )

    def test_a_chart_is_a_chat_when_there_is_none(self):
        self.assertIn('"chart" is probably "chat"', L.misheard("click on the chart", self.CHATS))
        self.assertEqual(
            L.misheard("click on the chart", [*self.CHATS, control("Chart of sales", L.BUTTON, 9, 900)]), []
        )

    def test_only_many_words_can_be_a_song(self):
        for said, can in (
            ("mute the third chart", False),
            ("I want you to mute the 3rd group.", False),
            ("Sev", False),
            ("Oh baby baby hold me tonight under the moonlight", True),
            ("எப்போ வருவ அப்படின்னு கேளு அவகிட்ட இப்போ", False),
        ):
            self.assertEqual(L.sings(said), can, said)
        playing = L.sight(
            "Oh baby baby hold me tonight under the moonlight", "Edge", self.CHATS, [], [], playing="“X” is playing"
        )
        self.assertIn("may be lines of that song", playing)
        self.assertNotIn("Sound:", L.sight("mute the third chart", "Edge", self.CHATS, [], [], playing="“X” is paused"))
        self.assertIn("Sound:", L.sight("play the song again", "Edge", self.CHATS, [], [], playing="“X” is paused"))


class OneWord(unittest.TestCase):
    def test_one_word_that_sounds_like_a_button(self):
        """“Sev”, while a small window asked whether to save. It was taken for “Not now”."""
        rows = [
            control("Save", L.BUTTON, 10, 10),
            control("Not now", L.BUTTON, 80, 10),
            control("Home", L.LINK, 10, 80),
            control("Settlements", L.LINK, 10, 120),
        ]
        for said in ("Sev", "Seev."):
            hint = f'"{said.strip(".")}" is probably "Save" #1'
            self.assertEqual(L.misheard(said, rows), [hint])
            self.assertEqual(L.misheard(f'go there\nThen the user said: "{said}"', rows), [hint])
        for said in ("Save", "Yes", "Sev it all", "Stop", "Home", "Payments"):
            self.assertEqual(L.misheard(said, rows), [], said)


class Lists(unittest.TestCase):
    AREA = (0, 0, 1000, 800)

    def test_only_the_page_and_the_tabs_of_a_browser_are_listed(self):
        rows = L.shortlist(
            [
                control("Minimize", BUTTON, 900, 5),
                control("Address and search bar", EDIT, 100, 50, value="example.org"),
                control("Shop", DOC, 0, 90, 1000, 700, value="http://example.org"),
                control("Buy milk", CHECK, 50, 200, togglable=True, toggle=1),
                control("Shop - Memory usage - 21.0 MB", TAB, 20, 10, selected=True),
                control("Mail", TAB, 240, 10),
            ],
            self.AREA,
            browser=True,
        )
        self.assertEqual(names(rows), ["checkbox Buy milk", "tab Shop", "tab Mail"])

    def test_what_a_row_already_says_is_not_repeated(self):
        rows = L.shortlist(
            [
                control("Asha Rao 9:58 PM see you", DATA, 0, 100, 400, 70),
                control("Asha Rao 9:58 PM see you", DATA, 60, 110, 300, 40),
                control("Asha Rao", TEXT, 60, 110, 80, 18),
                control("Save", BUTTON, 500, 100, 80, 30),
                control("Save", TEXT, 510, 105, 40, 18),
                control("Total: 12", TEXT, 500, 200, 90, 18),
            ],
            self.AREA,
        )
        self.assertEqual(names(rows), ["item Asha Rao 9:58 PM see you", "button Save", "text Total: 12"])

    def test_the_details_of_a_file_belong_to_its_line_and_are_no_fields(self):
        rows = L.shortlist(
            [
                control("notes", ROW, 100, 200, 600, 24),
                control("Name", EDIT, 120, 202, 200, 19, value="notes"),
                control("Type", EDIT, 400, 202, 120, 19, value="Text Document"),
                control("Size", EDIT, 540, 202, 60, 19, value="1 KB"),
                control("New folder", ROW, 100, 230, 600, 24),
                control("New folder", EDIT, 120, 232, 90, 19, value="New folder", readonly=False, focused=True),
            ],
            self.AREA,
        )
        self.assertEqual(
            L.written(rows).split("\n"),
            [
                "item notes #1 [Text Document, 1 KB]",
                "item New folder #2",
                'field New folder #3 = "New folder" (cursor here)',
            ],
        )

    def test_the_lines_of_a_text_can_be_told_apart(self):
        self.assertEqual(
            L.written([control("Text editor", DOC, value="One\r\nTwo\rThree")]),
            'document Text editor #1 = "One\\nTwo\\nThree"',
        )

    def test_nameless_things_are_left_out_but_not_fields(self):
        rows = L.shortlist(
            [
                control("", BUTTON),
                control("", EDIT),
                control("", PANE),
                control("Off", BUTTON, enabled=False),
                control("Far", BUTTON, 2000, 100),
            ],
            self.AREA,
        )
        self.assertEqual(names(rows), ["field ", "button Off"])

    def test_a_button_without_a_name_says_what_the_app_calls_it(self):
        rows = L.shortlist(
            [
                control("", BUTTON, 10, 10, 30, 30, id="CloseButton"),
                control("", BUTTON, 50, 10, 30, 30, help="Download the file"),
                control("", BUTTON, 90, 10, 30, 30, id="4f3a-99120077"),
                control("", IMAGE, 130, 10, 30, 30, id="LogoImage"),
            ],
            self.AREA,
        )
        self.assertEqual(names(rows), ["button Close Button", "button Download the file"])

    def test_the_buttons_of_the_browser_are_there_when_they_are_wanted(self):
        entries = [
            control("Refresh", BUTTON, 40, 50),
            control("Address and search bar", EDIT, 100, 50, value="example.org"),
            control("Shop", DOC, 0, 90, 1000, 700),
            control("Buy", BUTTON, 50, 200),
        ]
        self.assertEqual(names(L.shortlist(entries, self.AREA, browser=True)), ["button Buy"])
        self.assertEqual(
            names(L.shortlist(entries, self.AREA, browser=True, whole=True)),
            ["button Refresh", "field Address and search bar", "button Buy"],
        )

    def test_what_lies_on_top_comes_first(self):
        page = [control("Save", BUTTON, 50, 200), control("Copy", 50011, 300, 300)]
        rows = L.together(
            page,
            [control("Copy", 50011, 300, 300), control("Allow", BUTTON, 20, 60), control("Block", BUTTON, 120, 60)],
        )
        self.assertEqual(
            L.written(rows).split("\n"),
            ["button Allow #1 (on top)", "button Block #2 (on top)", "button Save #3", "menu item Copy #4"],
        )

    def test_the_model_sees_state_and_content(self):
        rows = [
            control("Bread", CHECK, togglable=True, toggle=1),
            control("Title", EDIT, value="Dentist", focused=True, readonly=False),
            control("Day", COMBO, value="Monday", expanded=0),
            control("Week", TAB, selected=True),
            control("Save", BUTTON, enabled=False),
            control("", EDIT),
            control("Bold", BUTTON, togglable=True, toggle=0),
        ]
        self.assertEqual(
            L.written(rows).split("\n"),
            [
                "checkbox Bread #1 (on)",
                'field Title #2 = "Dentist" (cursor here)',
                'dropdown Day #3 = "Monday"',
                "tab Week #4 (selected)",
                "button Save #5 (disabled)",
                "field without a name #6",
                "button Bold #7 (off)",
            ],
        )

    def test_a_long_page_is_cut_but_keeps_its_buttons(self):
        rows = L.shortlist(
            [control(f"Paragraph {n} " + "word " * 60, TEXT, 0, n, 600, 1) for n in range(400)]
            + [control("Next", BUTTON, 10, 700)],
            self.AREA,
        )
        self.assertLess(len(L.written(rows)), 13000)
        self.assertIn("button Next", names(rows))

    def test_secrets_do_not_leave_the_pc(self):
        text = L.question(
            "Open Asha",
            "Edge",
            [control("API key", TEXT), control("sk-abcdefghijklmnop1234", TEXT, y=140), control("Save", BUTTON, y=200)],
            [],
            [],
        )
        self.assertNotIn("sk-abc", text)
        self.assertIn("button Save", text)

    def test_the_same_control_is_found_again_after_the_list_changed(self):
        old = control("Remove", BUTTON, 500, 200)
        now = [
            control("Remove", BUTTON, 500, 160),
            control("Remove", BUTTON, 500, 204),
            control("Remove", BUTTON, 500, 260),
        ]
        self.assertEqual(L.again(old, now)["rect"][1], 204)
        self.assertIsNone(L.again(old, [control("Remove", LINK, 500, 200), control("Delete", BUTTON, 500, 200)]))
        self.assertEqual(L.again(control("Save", BUTTON, 10, 10), [control("Save", BUTTON, 700, 600)])["rect"][0], 700)
        self.assertIsNone(
            L.again(old, [control("Remove", BUTTON, 500, 400), control("Remove", BUTTON, 500, 460)]),
            "one of several that all moved far",
        )
        field = control("", EDIT, 100, 100, value="a")
        self.assertIsNotNone(L.again(field, [control("", EDIT, 100, 100, value="abc")]))


class Rivals(unittest.TestCase):
    def test_who_is_meant(self):
        rows = [
            control(name, ROW, 100, 100 + 40 * n)
            for n, name in enumerate(("Asha Rao see you", "Asha Rao Work the slides", "Ravi Kumar hello", "Noor ok"))
        ]
        for task, n, asks in (
            ("Open the chat with Asha and write that I am late", 0, ["Asha Rao", "Asha Rao Work"]),
            ("Tell Asha hello", 1, ["Asha Rao Work", "Asha Rao"]),
            ("Open the chat with Asha Rao", 0, []),
            ("Tell Asha Rao Work hello", 1, []),
            ("Tell Asha from work hello", 1, []),
            ("Tell Ravi hello", 2, []),
            ("Open the mail from Asha", 0, []),
            ("Tell Noor hello", 3, []),
            ("Tell Asha I will be late for work", 0, ["Asha Rao", "Asha Rao Work"]),
            ("Tell Asha I sent the mail", 0, ["Asha Rao", "Asha Rao Work"]),
            ("Let Asha know I am late", 0, ["Asha Rao", "Asha Rao Work"]),
            ("Share this with Asha", 0, ["Asha Rao", "Asha Rao Work"]),
        ):
            self.assertEqual(L.rivals(task, rows[n], rows), asks, task)

    def test_only_the_last_name(self):
        rows = [control(name, ROW, 100, 100 + 40 * n) for n, name in enumerate(("Asha Rao", "Tom Rao", "Ravi Kumar"))]
        self.assertEqual(L.rivals("Open Rao's chat", rows[0], rows), ["Asha Rao", "Tom Rao"])
        self.assertEqual(L.rivals("Open the chat with Tom Rao", rows[1], rows), [])

    def test_new_message_is_nobody(self):
        rows = [control(name, ROW, 100, 100 + 40 * n) for n, name in enumerate(("New Message", "New Group"))]
        self.assertEqual(L.rivals("Start a new chat", rows[0], rows), [])

    def test_the_open_chat_stays_the_open_one_beside_its_link(self):
        for kind in (LINK, BUTTON):
            entries = [
                control("Asha Rao Work", ROW, 0, 100, 360, 50, selected=True),
                control("9:05 PM", TEXT, 300, 104, 50, 20),
                control("Asha Rao Work", kind, 10, 110, 200, 20),
                control("Asha Rao", ROW, 0, 160, 360, 50),
                control("8:05 PM", TEXT, 300, 164, 50, 20),
                control("Asha Rao", kind, 10, 170, 200, 20),
            ]
            rows = L.shortlist(entries, (0, 0, 1000, 800), "msedge.exe", False)
            self.assertEqual(L.addressed("Tell Asha Rao hello", rows)[:2], ("other", "Asha Rao Work"), rows)
            chat = next(r for r in rows if r["title"] == "Asha Rao")
            self.assertEqual(L.rivals("Tell Asha hello", chat, rows), ["Asha Rao", "Asha Rao Work"])

    def test_the_line_says_more_than_what_is_nearest(self):
        rows = [
            control("Milk", TEXT, 100),
            control("Sold out", TEXT, 320, w=80),
            control("Delete", BUTTON, 420, w=60),
            control("Delete", BUTTON, 420, 200, w=60),
        ]
        self.assertEqual(L.beside(rows[2], rows), "Milk, Sold out")

    def test_things_of_the_same_price(self):
        rows = [
            r
            for n, name in enumerate(("Bread", "Eggs"))
            for r in (
                control(name, TEXT, 100, 100 + 40 * n, 100),
                control("$4.00", TEXT, 300, 100 + 40 * n, 60),
                control("Remove", BUTTON, 400, 100 + 40 * n, 60),
            )
        ]
        self.assertEqual([L.beside(r, rows) for r in rows if r["title"] == "Remove"], ["Bread", "Eggs"])


class Recipient(unittest.TestCase):
    def test_whom_the_task_writes_to(self):
        for task, name in (
            ('Send "hi" to NOR in the messaging app.', "NOR"),
            ("Tell Asha Rao that I am late", "Asha Rao"),
            ('Send "Give it to Tom" to Noor', "Noor"),
            ("Reply to her that it is fine", ""),
            ("Go to WhatsApp and tell Noor hi", "Noor"),
            ("Send the notes to WhatsApp", ""),
            ("Tell mum that I moved to Berlin", ""),
            ("Go to Chrome, open the chat and tell Praya hi", "Praya"),
            ('Send "hi" and that photo to Tom on WhatsApp', "Tom"),
            ("Write hi and send that photo to Tom", "Tom"),
            ("Write that I spoke to Tom", ""),
            ("Please tell Priya that I spoke to Tom", "Priya"),
            ("Tell that to Tom", "Tom"),
            ("Let my sister know that I moved to Berlin", ""),
            ("Let Priya know that I spoke to Tom", ""),
            ("Answer in the open chat that I moved to Berlin", ""),
        ):
            self.assertEqual(L.recipient(task), name, task)

    def test_the_same_name_misheard(self):
        for a, b in (
            ("NOR", "Noor"),
            ("Ashurao", "Asha Rao"),
            ("Asher", "Asha Rao"),
            ("Family", "Family group"),
            ("Kaveen Anna", "Kavin"),
        ):
            self.assertTrue(L.fits(a, b), (a, b))
        for a, b in (("NOR", "Asha Rao"), ("Noor", "Asha Rao"), ("Priya", "Ravi Kumar"), ("Asha Rao", "Weekend Trip")):
            self.assertFalse(L.fits(a, b), (a, b))


class Overtaken(unittest.TestCase):
    def test_a_price_that_changed_with_the_click(self):
        old = [
            control("59 dollars · 4.3 stars", TEXT),
            control("74 dollars · 4.4 stars", TEXT, y=200),
            control("Cart: empty", TEXT, y=300),
        ]
        new = [control("159 dollars · 4.3 stars", TEXT), old[1], control("Cart: Nova Lite", TEXT, y=300)]
        saw = [L.news(old, new)]
        self.assertIn('"159 dollars · 4.3 stars"', L.overtaken("Added Nova Lite ($59) to the cart.", saw, new))
        for claim in (
            "Added Nova Lite to the cart.",
            "Added Nova Lite. It costs $159 now, before it was $59.",
            "Pulse costs 74 dollars.",
        ):
            self.assertEqual(L.overtaken(claim, saw, new), "", claim)
        self.assertEqual(
            L.overtaken("It is 9:05.", ['new: text "9:06"; gone: text "9:05"'], [control("9:06", TEXT)]), ""
        )


class Brief(unittest.TestCase):
    def test_what_worked_is_never_forgotten(self):
        story = ['click "Add to cart": something on it moved', 'click "Menu": nothing on the screen changed'] + [
            'click "OK": something on it moved',
            'type into "Text editor"',
        ] * 14
        got = L.brief(story)
        self.assertEqual((got[0], len(got)), (story[0], 21))
        self.assertEqual(L.brief(story[:5]), story[:5])


class Beside(unittest.TestCase):
    def test_equal_buttons_say_what_they_belong_to(self):
        """“Remove the eggs”: the button came before its line in the list, and seemed to belong to the bread."""

        def line(name, y):
            return [control("Remove", BUTTON, 900, y - 6, 60), control(name, CHECK, 300, y)]

        rows = L.shortlist(
            [control("Groceries", TEXT, 300, 200), *line("Bread", 300), *line("Eggs", 347)], (0, 0, 1000, 800)
        )
        said = [text for text in L.written(rows).splitlines() if "Remove" in text]
        self.assertEqual(["Bread" in said[0], "Eggs" in said[1], len(said)], [True, True, 2], said)
        self.assertIn("beside", said[0])

    def test_a_line_that_is_called_like_its_button(self):
        """Edge calls <li>☐ Eggs [Remove]</li> “Remove”. The button was left out for that, and the click on the line did nothing."""
        rows = [control("Groceries", TEXT, 500, 230)]
        for name, y in (("Bread", 283), ("Eggs", 339)):
            rows += [
                control("Remove", ROW, 507, y, 964, 57),
                control(name, CHECK, 511, y + 21, 13, 14),
                control("Remove", BUTTON, 1388, y + 8, 83, 40),
            ]
        got = [r for r in L.shortlist(rows, (0, 0, 1500, 900)) if r["title"] == "Remove"]
        self.assertEqual([(r["kind"], r.get("beside")) for r in got], [(BUTTON, "Bread"), (BUTTON, "Eggs")])

    def test_a_panel_is_no_line(self):
        rows = [
            control("Mails", L.LIST, 500, 100, 300, 600),
            control("Archive", BUTTON, 100, 200),
            control("Archive", BUTTON, 900, 380),
        ]
        self.assertFalse([r for r in L.shortlist(rows, (0, 0, 1500, 900)) if r.get("beside")])

    def test_the_neighbours_price_is_not_named(self):
        """Two cards side by side: “Buy now” of the second one stood “beside $ 79”, the price of the first."""
        rows = []
        for x, name, price in ((100, "Nova Lite", "$ 79"), (500, "Nova Max", "$ 159")):
            rows += [
                control(name, TEXT, x, 100),
                control(price, TEXT, x, 200, 60),
                control("Buy now", BUTTON, x + 80, 198, 90),
            ]
        self.assertFalse([r for r in L.shortlist(rows, (0, 0, 1000, 800)) if r.get("beside")])


class Misheard(unittest.TestCase):
    """Speech writes names its own way. What sounds like a name on the screen is pointed out to the model."""

    ROWS = [
        control("Search or start a new chat", EDIT, y=60),
        control("Weekend Trip 10:51 PM Asha Rao: bring snacks", DATA, y=100),
        control("Mina Iyer 10:47 PM call me", DATA, y=170),
        control("Kaveen Anna 10:05 PM did you eat", DATA, y=240),
        control("Asha Rao 9:58 PM see you tomorrow", DATA, y=310),
        control("Settings", BUTTON, y=400),
    ]

    def hints(self, task):
        return L.misheard(task, self.ROWS)

    def test_a_name_that_sounds_like_one_on_the_screen(self):
        self.assertEqual(self.hints("Open Asher Rao"), ['"Asher Rao" is probably "Asha Rao" #5'])
        self.assertEqual(self.hints("Tell Meena Iyer that I am late"), ['"Meena Iyer" is probably "Mina Iyer" #3'])
        self.assertEqual(
            self.hints("Send a message to Kavin Ana saying hello"), ['"Kavin Ana" is probably "Kaveen Anna" #4']
        )
        self.assertEqual(self.hints("Tell Meena I am late"), ['"Meena" is probably "Mina" #3'])

    def test_a_name_that_was_heard_as_one_word(self):
        for heard in ("Asherau", "Ashurao", "Asharao"):
            self.assertEqual(
                self.hints(f'Send "late" to {heard} in the messenger'), [f'"{heard}" is probably "Asha Rao" #5']
            )
        for other in ("Aishwarya", "Azure", "Saturday", "Notepad"):
            self.assertEqual(self.hints(f"Write to {other}"), [], other)

    def test_no_hint_for_what_is_there_or_nowhere(self):
        for task in (
            "Open Asha Rao",
            "Open the settings",
            "Add milk to Groceries",
            "Tell Ravi Menon hello",
            "Open Settings",
            "Write Dear Tom",
        ):
            self.assertEqual(self.hints(task), [], task)

    def test_the_question_carries_the_hint(self):
        self.assertIn(
            'Names: "Asher Rao" is probably "Asha Rao" #5', L.question("Open Asher Rao", "Edge", self.ROWS, [], [])
        )


class Replies(unittest.TestCase):
    def orders(self, text):
        return [(o.verb, o.n, o.text) for o in L.parse(text)]

    def test_lines_become_orders(self):
        self.assertEqual(
            self.orders(
                "click Save #5\ntype Title #6: Buy milk\\nand eggs\nadd Text #7: more\npick Day #3: Friday\npress Ctrl+S\nscroll down\nscroll List #4 up\nopen WhatsApp\nwait\ndone: Added it."
            ),
            [
                ("click", 5, ""),
                ("type", 6, "Buy milk\nand eggs"),
                ("add", 7, "more"),
                ("pick", 3, "Friday"),
                ("press", 0, "ctrl+s"),
                ("scroll", 0, "down"),
                ("scroll", 4, "up"),
                ("open", 0, "WhatsApp"),
                ("wait", 0, ""),
                ("done", 0, "Added it."),
            ],
        )
        self.assertEqual(
            self.orders('```\n- click button Save #5\ntype: hello: world\nclick "Asha" #9\nclick 7\n```'),
            [("click", 5, ""), ("here", 0, "hello: world"), ("click", 9, ""), ("click", 0, "")],
        )

    def test_the_name_beside_a_number_is_a_check(self):
        rows = [
            control(name, BUTTON, y=30 * n)
            for n, name in enumerate(
                ("Zero", "One", "Two", "Three", "Four", "Remove", "Remove", "Asha Rao 9:58 PM see you", ""), 1
            )
        ] + [control("Add an item", EDIT, y=400)]

        def meant(line):
            order = L.parse(line)[0]
            row = L.meant(order, rows)
            return (rows.index(row) + 1 if row else None, order.text)

        self.assertEqual(meant("click Three #4"), (4, ""))
        self.assertEqual(meant("click Three #5"), (4, ""), "the name counts")
        self.assertEqual(meant('click button "Three" #5'), (4, ""))
        self.assertEqual(meant("click Three"), (4, ""))
        self.assertEqual(meant("click 4 Three"), (4, ""))
        self.assertEqual(meant("click 3"), (3, ""), "only a number")
        self.assertEqual(meant("click Remove #7"), (7, ""), "of several with one name the number decides")
        self.assertEqual(meant("click Asha Rao #8"), (8, ""))
        self.assertEqual(meant("click Asha Rao #2"), (8, ""))
        self.assertEqual(meant("click button without a name #9"), (9, ""))
        self.assertEqual(meant("click Seven #3"), (None, ""), "neither the name nor the number can be right")
        self.assertEqual(meant("type Add an item #10: Milk"), (10, "Milk"))
        self.assertEqual(meant("type Add an item #3: Milk: two litres"), (10, "Milk: two litres"))
        self.assertEqual(meant("type Add an item: Milk"), (10, "Milk"))
        rows[0]["title"], rows[1]["title"] = "5", "17"
        self.assertEqual(meant("click 5 #1"), (1, ""), "a day in a calendar")
        self.assertEqual(meant("click 17"), (2, ""))

    def test_a_text_over_several_lines_stays_one_text(self):
        self.assertEqual(
            self.orders("type Message #6: Dear Asha,\nsee you at 5.\nclick Next #7"),
            [("type", 6, "Dear Asha,\nsee you at 5."), ("click", 7, "")],
        )

    def test_anything_else_is_dropped(self):
        self.assertEqual(self.orders("I would click the button.\nrun del *.*\npress win+r"), [])
        self.assertEqual(self.orders("done"), [("done", 0, "")])

    def test_the_rarer_forms(self):
        self.assertEqual(
            self.orders(
                "now: Filling in the form\nselect: two eggs\nfind: opening hours\nread: What does it cost?\nclose\nclose window."
            ),
            [
                ("now", 0, "Filling in the form"),
                ("select", 0, "two eggs"),
                ("find", 0, "opening hours"),
                ("read", 0, "What does it cost?"),
                ("close", 0, ""),
                ("close", 0, ""),
            ],
        )
        order = L.parse("right Report #3")[0]
        self.assertEqual((order.verb, order.n, order.name), ("right", 3, "Report"))
        order = L.parse("drag Report #3 to Old files #7")[0]
        self.assertEqual((order.n, order.name, order.to.n, order.to.name), (3, "Report", 7, "Old files"))
        order = L.parse("double at 120, 45: the map")[0]
        self.assertEqual((order.verb, order.at, order.name), ("double", (120, 45), "the map"))
        order = L.parse("drag at 1,2 to 30,40: the knob")[0]
        self.assertEqual((order.at, order.to.at, order.name), ((1, 2), (30, 40), "the knob"))

    def test_fields_of_the_person_say_only_whether_something_is_in_them(self):
        rows = L.public(
            [
                control("Security code", EDIT, value="913"),
                control("", EDIT, y=140, value="4111", id="cardNumber"),
                control("", EDIT, y=180, value="77", help="6-digit code"),
                control("PIN", TEXT, y=220),
                dict(control("", EDIT, y=260, value="55"), above="PIN"),
                control("Name on card", EDIT, y=300),
                control("City", EDIT, y=340, value="Pune"),
            ]
        )
        self.assertEqual(
            [r["title"] and (r["value"] or r.get("filled")) or r.get("filled") for r in rows],
            [True, True, True, None, True, False, "Pune"],
        )
        self.assertNotRegex(L.written(rows), "913|4111|77|55")
        self.assertIn("field Security code #1 (filled)", L.written(rows))

    def test_a_page_with_a_password_field_keeps_every_field_to_itself(self):
        rows = [
            control("Email", EDIT, value="a.person@example.org", locked=True),
            control("Sign in", BUTTON, y=200, locked=True),
        ]
        text = L.question("Open my mail", "Edge", L.public(rows), [], [])
        self.assertIn("field Email", text)
        self.assertNotIn("a.person", text)
        self.assertEqual(
            L.news(L.public(rows), L.public([dict(rows[0], value="b.person@example.org"), rows[1]])).count("person"), 0
        )

    def test_a_code_in_the_list_is_masked_and_the_line_can_still_be_clicked(self):
        rows = [
            control("Bank 9:58 PM your code is 482 913", DATA),
            control("Shop, Pune 411001", DATA, y=150),
            control("Order 123456", DATA, y=200),
        ]
        text = L.question("Open the mail of the bank", "Mail", rows, [], [])
        self.assertNotIn("482", text)
        self.assertIn("Pune 411001", text)
        self.assertIn("Order 123456", text)
        line = next(line for line in text.splitlines() if "Bank" in line).replace("item ", "")
        self.assertIs(L.meant(L.parse("click " + line)[0], rows), rows[0])

    def test_names_of_fields_that_are_no_secret(self):
        from ffdrive.cloud_drive import theirs

        for name in (
            "Title",
            "Postal code",
            "ZIP code",
            "Postleitzahl",
            "Code postal",
            "Código postal",
            "Country code",
            "Promo code",
            "Phone number",
            "Order number",
            "Card title",
            "Pinned note",
            "Opinion",
            "Passport name",
            "Compass",
            "Source code",
            "Account name",
            "Tanja",
            "Spinner",
            "Expected date",
        ):
            self.assertFalse(theirs(name), name)
        for name in (
            "Neues Passwort",
            "Kennwort bestätigen",
            "SMS-TAN",
            "Prüfziffer",
            "Kartennummer",
            "Kontonummer",
            "Mot de passe",
            "Numéro de carte",
            "Cryptogramme visuel",
            "Contraseña",
            "Número de tarjeta",
            "one_time_code",
            "CVC",
            "IBAN",
            "MM/YY",
            "Mother's maiden name",
            "Recovery code",
        ):
            self.assertTrue(theirs(name), name)

    def chat(self, head, *chats):
        rows = [control(c, DATA, 0, 60 + 50 * n, 360) for n, c in enumerate(chats)]
        box = control("Type a message", EDIT, 400, 700, 600)
        return [*rows, control(head, TEXT, 420, 10), control("see you", TEXT, 420, 100), box], box

    def test_the_name_in_a_line_is_told_from_what_stands_behind_it(self):
        line = control("Asha Rao Work The slides are ready", L.ROW, 100, 100, 300, 60)
        cell = control("Asha Rao Work The slides are ready", L.CELL, 102, 102, 290, 50)
        who, what = (
            control("Asha Rao Work", L.TEXT, 105, 105, 90, 20),
            control("The slides are ready", L.TEXT, 105, 130, 150, 20),
        )
        other = (
            control("Asha Rao see you tomorrow", L.ROW, 100, 170, 300, 60),
            control("Asha Rao", L.TEXT, 105, 175, 60, 20),
        )
        rows = L.shortlist(
            [
                line,
                cell,
                who,
                what,
                *other,
                control("Save", L.BUTTON, 100, 300),
                control("Save", L.TEXT, 105, 302, 50, 20),
            ],
            (0, 0, 1000, 800),
        )
        self.assertEqual(
            L.written(rows).splitlines(),
            ["item Asha Rao Work | The slides are ready #1", "item Asha Rao | see you tomorrow #2", "button Save #3"],
        )
        for name in (
            "Asha Rao Work | The slides are ready",
            "Asha Rao Work",
            "item Asha Rao Work | The slides are ready",
        ):
            self.assertIs(L.meant(L.parse(f"click {name} #1")[0], rows), rows[0])
        box = control("Type a message", L.EDIT, 500, 600, 300, 40, readonly=False)
        head = control("Asha Rao", L.TEXT, 500, 20, 90, 20)
        for task, sure in (("Tell Asha Rao hello", "same"), ("Tell Asha Rao Work hello", "other")):
            self.assertEqual(L.addressed(task, [*rows, head, box], box)[0], sure, task)

    def test_a_chat_is_the_right_one_by_its_whole_name(self):
        both = (
            "Weekend Trip Asha Rao: bring snacks",
            "Asha Rao see you",
            "Asha Rao Work the slides",
            "Tom 9:10",
            "Tom Office 8:00",
        )
        for task, head, there, sure in (
            ('Send "hi" to Asha Rao', "Asha Rao", both, "same"),
            ('Send "hi" to Asha Rao', "Asha Rao Work", both, "other"),
            ('Send "hi" to Asha Rao Work', "Asha Rao", both, "other"),
            ('Send "hi" to Asha Rao Work', "Asha Rao Work", both, "same"),
            ("tell Asher Rao I am late", "Asha Rao", both, "same"),
            ("Tell Tom I am late", "Tom Office", both, "other"),
            ("Tell Asha hi", "Asha Rao", both[:2], "same"),
            ("Tell Asha Rao hi", "Asha Rao Work", both[2:], "near"),
            ("Tell Asha Rao hi", "Ravi Kumar", both, ""),
            ("Tell Asha Rao hi", "Asha Rao online", both, "same"),
            ('Send "Asha Rao Work called" to Ravi Kumar', "Ravi Kumar", both, "same"),
        ):
            rows, box = self.chat(head, *there)
            self.assertEqual(L.addressed(task, rows, box)[0], sure, (task, head))

    def test_a_name_that_was_heard_as_one_word_still_names_the_chat(self):
        both = ("Asha Rao see you", "Asha Rao Work the slides")
        for head, sure in (("Asha Rao", "same"), ("Asha Rao Work", "other")):
            rows, box = self.chat(head, *both)
            self.assertEqual(L.addressed("Send “hi” to Asharao", rows, box)[:2], (sure, head))
        rows, box = self.chat("Mary Ann", "Mary Ann hello")
        self.assertEqual(
            L.addressed("Send “hi” to Marina", rows, box)[0], "", "then the question says whose chat it is"
        )
        rows, box = self.chat("Ravi Kumar", *both)
        self.assertEqual(L.addressed("Send “hi” to Asherau", rows, box)[0], "")
        self.assertEqual(L.heading(rows, box), "Ravi Kumar")

    def test_a_task_about_passwords_is_told_and_what_the_page_holds_is_not(self):
        text = L.question(
            "Open the password settings",
            "Settings",
            [control("Password: hunter2", TEXT), control("Change", BUTTON, y=200)],
            [],
            [],
        )
        self.assertIn("Open the password settings", text)
        self.assertNotIn("hunter2", text)


if __name__ == "__main__":
    unittest.main()
