"""Free checks for playing what is on the page: which words point at it, what can be played there, which one is meant.

No network, no input, no real windows. The pages are built like the real ones, the songs and people are invented.
Run: app\\brain\\python\\python.exe -B tests\\benchmark\\test_onpage.py
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ffdrive import ground, names, nowplaying, onpage as O, router, uia, window_actions, winutil as wu  # noqa: E402
from ffdrive.names import BUTTON, CHECK, DATA, GROUP, LINK, ROW, TAB, TEXT  # noqa: E402

AREA = (147, 40, 1513, 933)
YTM, YT, SPOTIFY = "https://music.youtube.com/", "https://www.youtube.com/", "https://open.spotify.com/"


def row(kind, title, x, y, w, h, value=""):
    return dict(kind=kind, title=title, rect=(x, y, w, h), enabled=True, selected=False, value=value)


def song(n, title, by, y, length="4 minutes, 1 second", address=None):
    """A line of a playlist on YouTube Music."""
    return [
        row(BUTTON, f"Play {title} - {by[0]} - {length}", 861, y, 33, 32),
        row(LINK, title, 917, y - 5, 160, 17, address or f"{YTM}watch?v=a{n}&list=L1"),
        *(row(LINK, who, 917 + 135 * k, y + 20, 90, 17, f"{YTM}channel/UC{who[:3]}") for k, who in enumerate(by)),
    ]


TOP = [
    row(BUTTON, "Guide", 176, 140, 24, 24),
    row(LINK, "Home", 220, 140, 72, 24, YTM),
    row(LINK, "Library", 160, 288, 224, 48),
    row(LINK, "Sign in", 1321, 136, 75, 32, "https://accounts.google.com/ServiceLogin?ltmpl=music"),
]
YTM_LIST = [
    *TOP,
    row(BUTTON, "Save to library", 553, 708, 41, 41),
    row(LINK, "Save to library", 555, 710, 37, 37, YTM + "#"),
    row(BUTTON, "Play Evening Walks", 625, 696, 65, 65),
    row(BUTTON, "Action menu", 723, 710, 37, 37),
    *song(1, "Silver Lines", ["Tara Quill", "Lena Dov"], 266),
    *song(2, "Copper Moon (Duet)", ["Omar Vey", "Lena Dov"], 342),
    *song(
        3, "Paper Boats - Lyrical - Harbor | Omar Vey | Songs of Rain", ["Lena Dov"], 418, address=YTM + "podcast/Alv1"
    ),
    *song(4, "Hymn for the Morning", ["Tara Quill"], 494),
    *song(5, "Twenty One Steps", ["Ada Finch"], 570),
]


def card(n, title, x):
    """A playlist on the start page of YouTube Music."""
    address = f"{YTM}playlist?list=P{n}"
    return [
        row(ROW, title + "Tara Quill, Omar Vey", x, 380, 163, 249),
        row(LINK, f"Play {title} Action menu", x, 380, 163, 163, address),
        row(BUTTON, f"Play {title}", x + 110, 490, 41, 41),
        row(BUTTON, "Action menu", x + 122, 388, 37, 37),
        row(LINK, title, x, 558, 155, 17, address),
    ]


def hit(n, title, by, y):
    """A song on the start page: the button does not name who sings."""
    return [
        row(ROW, f"{title}{', '.join(by)} • 1.1B plays", 490, y, 437, 49),
        row(BUTTON, f"Play {title}", 506, y + 8, 33, 33),
        row(LINK, title, 562, y + 6, 199, 17, f"{YTM}watch?v=s{n}&list=RD{n}"),
        *(row(LINK, who, 562 + 124 * k, y + 25, 120, 18, f"{YTM}channel/UC{who[:3]}") for k, who in enumerate(by)),
        row(LINK, title, 743, y + 25, 161, 18, f"{YTM}browse/MPREb_{n}"),
    ]


YTM_HOME = [
    *TOP,
    row(TAB, "Podcasts", 490, 230, 84, 36),
    *card(1, "90s Rainy Songs", 490),
    *card(2, "00s Rainy Dance", 676),
    row(BUTTON, "Play all", 1205, 723, 78, 37),
    row(BUTTON, "Next", 1367, 732, 19, 19),
    *hit(1, 'Silver Lines (From "Harbor")', ["Tara Quill", "Omar Vey"], 740),
    *hit(2, "Parsley", ["Ada Finch"], 804),
]
YT_RESULTS = [
    row(LINK, "YouTube Home", 208, 120, 123, 56, YT),
    row(TAB, "Videos", 639, 186, 68, 33),
    row(
        LINK,
        "Next-gen agents for any task.",
        932,
        250,
        234,
        22,
        "https://www.googleadservices.com/pagead/aclk?sa=L&ai=C1",
    ),
    row(
        LINK,
        "Agents from plan to launch.",
        932,
        280,
        148,
        14,
        "https://www.googleadservices.com/pagead/aclk?sa=L&ai=C1",
    ),
    row(
        LINK,
        "Calm Piano for Rain | 2 Hours of Soft Music | Café Sounds 2 hours, 2 minutes",
        932,
        344,
        489,
        52,
        YT + "watch?v=v1&list=RDv1&start_radio=1",
    ),
    row(LINK, "Go to channel Quiet Room", 932, 426, 32, 27, YT + "@QuietRoom"),
    row(LINK, "Quiet Room", 964, 430, 102, 19, YT + "@QuietRoom"),
    row(LINK, "1 hour, 5 minutes", 416, 640, 500, 280, YT + "watch?v=v2&pp=yg"),
    row(LINK, "night radio 📚 beats to study to", 932, 640, 347, 27, YT + "watch?v=v2&pp=yg"),
    row(LINK, "Night Owl", 964, 701, 42, 19, YT + "channel/UCn"),
]
YT_WATCH = [
    row(BUTTON, "Play", 598, 425, 69, 49),
    row(BUTTON, "Play (k)", 180, 662, 40, 41),
    row(BUTTON, "Next (SHIFT+n)", 280, 662, 52, 41),
    row(LINK, "#calm", 306, 825, 68, 21, YT + "hashtag/calm"),
    row(
        LINK,
        "Tara Quill - Silver Lines (Lyric) ft. Omar Vey 4 minutes, 22 seconds Tara Quill",
        1113,
        369,
        300,
        62,
        YT + "watch?v=w1&list=RDv1&index=2",
    ),
    row(
        LINK,
        "Omar Vey, Lena Dov - Sunflower Field (From the Film: Into the Field) 2 minutes, 42 seconds Omar Vey",
        1113,
        439,
        300,
        62,
        YT + "watch?v=w2&list=RDv1&index=3",
    ),
]


def track(title, by, y):
    whole = f"Play {title} by {by}"
    return [
        row(DATA, f"{whole} {title} {by} Add to Liked Songs 4:27", 977, y, 459, 56),
        row(BUTTON, whole, 986, y + 8, 40, 40),
        row(LINK, title, 1038, y + 7, 127, 22, SPOTIFY + "track/" + title[:3]),
        row(LINK, by, 1038, y + 29, 57, 20, SPOTIFY + "artist/4gz"),
        row(BUTTON, "Add to Liked Songs", 1317, y + 12, 16, 32),
        row(BUTTON, f"More options for {title} by {by}", 1402, y + 12, 17, 32),
    ]


SPOTIFY_PAGE = [
    row(LINK, "Spotify", 180, 136, 32, 32, SPOTIFY),
    row(ROW, "Songs", 551, 200, 65, 32),
    row(LINK, "Songs", 551, 200, 65, 32, SPOTIFY + "search/tara/tracks"),
    row(CHECK, "Songs", 551, 200, 65, 32),
    row(LINK, "Playlists", 697, 200, 76, 32, SPOTIFY + "search/tara/playlists"),
    row(LINK, "Tara Quill", 523, 460, 126, 43, SPOTIFY + "artist/4gz"),
    row(BUTTON, "Play", 896, 494, 48, 48),
    *track("Silver Lines", "Tara Quill", 329),
    *track("Standing by You", "Tara Quill", 385),
    *track("Copper Moon", "Omar Vey", 441),
    *track("Parsley", "Ada Finch", 497),
    row(GROUP, "This Is Tara Quill", 491, 642, 192, 273),
    row(BUTTON, "This Is Tara Quill By Spotify", 491, 642, 192, 273),
    row(BUTTON, "Play This Is Tara Quill", 614, 773, 49, 49),
    row(LINK, "This Is Tara Quill", 503, 829, 112, 23, SPOTIFY + "playlist/37i"),
]
APPLE = [
    row(BUTTON, "PLAY", 706, 724, 24, 25),
    row(LINK, "Top Results", 452, 194, 116, 22),
    row(
        LINK, "Tara Quill\u2004·\u2004Artist", 452, 229, 321, 118, "https://music.apple.com/us/artist/tara-quill/471744"
    ),
    row(
        LINK,
        "Tara Quill Essentials\u2004·\u2004Playlist\u202f·\u202fApple Music",
        792,
        229,
        321,
        118,
        "https://music.apple.com/us/playlist/tara-quill-essentials/pl.0b4",
    ),
    row(BUTTON, "Play", 804, 243, 91, 90),
    row(
        LINK,
        "Parsley\u2004·\u2004Song\u202f·\u202fAda Finch",
        1132,
        229,
        321,
        118,
        "https://music.apple.com/us/album/parsley/1122782080?i=1122782283",
    ),
    row(BUTTON, "Play", 1144, 243, 91, 90),
]
GAANA = [
    row(LINK, "New Songs", 502, 305, 101, 34, "https://gaana.com/newrelease"),
    row(LINK, "Top Playlist", 945, 305, 119, 34, "https://gaana.com/playlist"),
    row(LINK, "View details for Hot Top 50", 272, 422, 185, 197, "https://gaana.com/playlist/hot-top-50-1"),
    row(BUTTON, "More options", 405, 432, 42, 42),
    row(BUTTON, "Play", 397, 597, 50, 50),
    row(LINK, "View details for Hot Top 50", 292, 619, 74, 19, "https://gaana.com/playlist/hot-top-50-1"),
    row(LINK, "View details for Rainy Top 50", 492, 422, 185, 197, "https://gaana.com/playlist/rainy-top-50"),
    row(BUTTON, "Play", 617, 597, 50, 50),
    row(LINK, "View details for Rainy Top 50", 512, 619, 74, 19, "https://gaana.com/playlist/rainy-top-50"),
    row(BUTTON, "Play", 272, 845, 72, 73),
    row(TEXT, "Silver Lines", 356, 861, 181, 20),
    row(LINK, "Silver Lines", 356, 861, 181, 20, "https://gaana.com/song/silver-lines"),
    row(LINK, "Tara Quill", 356, 884, 79, 19, "https://gaana.com/artist/tara-quill"),
    row(BUTTON, "Play", 736, 845, 72, 73),
    row(LINK, "Parsley", 820, 861, 79, 20, "https://gaana.com/song/parsley"),
    row(LINK, "Ada Finch", 820, 884, 72, 19, "https://gaana.com/artist/ada-finch"),
]
SAAVN = [
    row(LINK, "Podcasts", 365, 120, 61, 64, "https://www.jiosaavn.com/original-podcasts"),
    row(LINK, "Playlists", 416, 312, 55, 64, "https://www.jiosaavn.com/search/playlist/tara"),
    row(BUTTON, "New Playlist", 196, 697, 147, 45),
]
for n, title in enumerate(('Silver Lines (From "KING")', "Silver Lines", "Parsley")):
    SAAVN += [
        row(ROW, f"{n + 1}k{title}Tara Quill, Omar Vey5:15", 416, 398 + 64 * n, 945, 65),
        row(BUTTON, f"Play {title}", 477, 410 + 64 * n, 41, 41),
        row(LINK, title, 539, 422 + 64 * n, 159, 17, f"https://www.jiosaavn.com/song/x{n}/IQ{n}"),
        row(LINK, "Tara Quill", 768, 422 + 64 * n, 70, 17, "https://www.jiosaavn.com/artist/tara-quill-songs/JO1"),
        row(LINK, "Omar Vey", 842, 422 + 64 * n, 65, 17, "https://www.jiosaavn.com/artist/omar-vey-songs/JO2"),
    ]
VIMEO = [
    row(LINK, "Preset", 371, 274, 35, 15, "https://vimeo.com/channels/staffpicks/videos/sort:preset/format:thumbnail"),
    row(LINK, "Vimeo Staff Picks", 342, 205, 302, 41, "https://vimeo.com/channels/staffpicks"),
    row(ROW, "A QUIET HOUSE directed by Nora Pell10 hours ago", 342, 318, 306, 232),
    row(
        LINK,
        "A QUIET HOUSE directed by Nora Pell 10 hours ago",
        342,
        318,
        306,
        227,
        "https://vimeo.com/channels/staffpicks/1257643144",
    ),
    row(
        LINK,
        "LUIS I. KING OF the SHEEP 1 day ago",
        667,
        318,
        306,
        227,
        "https://vimeo.com/channels/staffpicks/1254212411",
    ),
]
SOUND = "https://soundcloud.com/"


def upload(title, by, y, button="Play"):
    """A track on SoundCloud: nothing in its address tells that it is one."""
    maker = SOUND + by.lower().replace(" ", "")
    address = maker + "/" + title.lower().replace(" ", "-")
    return [
        row(LINK, title, 594, y, 161, 160, address),
        row(BUTTON, button, 778, y, 41, 40),
        row(LINK, by, 830, y - 1, 61, 22, maker),
        row(LINK, title, 830, y + 19, 355, 22, address),
        row(LINK, "# Piano", 1327, y + 22, 100, 24, SOUND + "tags/piano"),
        row(BUTTON, "Like", 778, y + 130, 81, 32),
        row(LINK, "View all comments", 1384, y + 137, 43, 16, address + "/comments"),
    ]


SOUNDCLOUD = [
    row(LINK, "Home", 426, 120, 55, 46, SOUND + "discover"),
    row(LINK, "Tracks", 218, 341, 43, 22, SOUND + "search/sounds?q=rain"),
    row(LINK, "# Pop", 288, 690, 54, 24, SOUND + "search/sounds?q=rain&filter.genre=pop"),
    *upload("Silver Lines", "Tara Quill", 358),
    *upload("Closed Here", "Omar Vey", 560, "Unavailable"),
    *upload("Parsley Tea", "Ada Finch", 762),
]
BANDCAMP = [
    row(LINK, "Privacy Policy", 812, 444, 89, 17, "https://bandcamp.com/privacy"),
    row(BUTTON, "Next", 565, 534, 33, 33),
]
for n, title in enumerate(("Silver Lines by Tara Quill", "All Light by Omar Vey")):
    BANDCAMP += [
        row(BUTTON, "Play", 629 + 223 * n, 453, 196, 195),
        row(LINK, title, 629 + 223 * n, 658, 196, 47, f"https://m{n}.bandcamp.com/album/a{n}?from=discover_page"),
    ]
NEWS = [
    row(LINK, "Home", 200, 120, 60, 30, "https://news.example/news"),
    row(LINK, "Video", 300, 120, 60, 30, "https://news.example/video"),
    row(LINK, "Playground closed after storm", 200, 300, 400, 60, "https://news.example/news/articles/c0123456"),
    row(BUTTON, "Play video", 700, 300, 60, 60),
]


class Wishes(unittest.TestCase):
    """What the person wants to hear or see."""

    def test_the_name_and_whether_the_words_point_at_the_screen(self):
        for text, title, here in (
            ("Play Midnight Rain", "Midnight Rain", False),
            ("Play Midnight Rain on the screen.", "Midnight Rain", True),
            ("Play Midnight Rain on my screen", "Midnight Rain", True),
            ("Can you play Midnight Rain from this page please?", "Midnight Rain", True),
            ("Please play the song called Midnight Rain here", "Midnight Rain", True),
            ("Play the song Midnight Rain that is on the screen", "Midnight Rain", True),
            ("Play the one called Midnight Rain", "Midnight Rain", True),
            ("Play Midnight Rain in this list", "Midnight Rain", True),
            ('Play "Midnight Rain" from the list', "Midnight Rain", True),
            ("Play Midnight Rain that you see here", "Midnight Rain", True),
            ("Play that song Midnight Rain", "Midnight Rain", True),
            ("Play the song Midnight Rain", "Midnight Rain", False),
            ("Play the track Midnight Rain by Tara Quill", "Midnight Rain by Tara Quill", False),
            ("Play Midnight Rain, the one by Tara Quill", "Midnight Rain by Tara Quill", False),
            ("Play Midnight Rain which I can see on this page", "Midnight Rain", True),
            # names that only look like pointing
            ("Play Here Comes the Sun", "Here Comes the Sun", False),
            ("Play This Is Tara Quill", "This Is Tara Quill", False),
            ("Play On the Floor", "On the Floor", False),
            ("Play Stand by Me", "Stand by Me", False),
            ("Play Second Hand News", "Second Hand News", False),
            ("Play One", "One", False),
            ("Play First Light", "First Light", False),
            ("Play That's Life", "That's Life", False),
            ("Play Wish You Were Here", "Wish You Were Here", False),
            ("Play Last Christmas", "Last Christmas", False),
            ("Play It's My Life", "It's My Life", False),
        ):
            wish = O.wish(text)
            self.assertEqual((wish.title, wish.here, wish.nth), (title, here, 0), text)

    def test_how_the_ear_writes_it(self):
        """A little pause in the middle becomes a full stop, and a short word grows together with the next one."""
        for text, title in (
            ("Play the song. This is Tara Quill.", "This is Tara Quill"),
            ("Playhousewife.", "housewife"),
            ("Play: Midnight Rain", "Midnight Rain"),
            ("Play, Midnight Rain.", "Midnight Rain"),
        ):
            self.assertEqual(O.wish(text).title, title, text)
        for text in (
            "Play the song. Open Notepad.",
            "Play. Open Notepad.",
            "Playlist.",
            "Playing.",
            "Player",
            "Playback",
            "Playlists",
            "Played",
            "Playstation",
            "Playground",
        ):
            self.assertIsNone(O.wish(text), text)

    def test_quotation_marks_are_no_part_of_a_name(self):
        for text, title in (
            ('Play "Viva La Vida" by Coldplay.', "Viva La Vida by Coldplay"),
            ('Play the song called "God Put a Smile" here.', "God Put a Smile"),
            ("Play “Silver Lines” on YouTube", "Silver Lines"),
        ):
            self.assertEqual(O.wish(text).title, title, text)

    def test_its_place_on_the_page(self):
        for text, nth, kind in (
            ("Play the second one", 2, ""),
            ("Play the first song", 1, "song"),
            ("Play the third video on the page", 3, "video"),
            ("Play the second song in the list", 2, "song"),
            ("Play song number four", 4, "song"),
            ("Play number 3", 3, ""),
            ("Play the 2nd one", 2, ""),
            ("Play the last song in this list", -1, "song"),
            ("Play the last one", -1, ""),
            ("Play the top result", 1, ""),
            ("Play the first result please", 1, ""),
            ("Play the 5th track", 5, "song"),
            ("Play the first playlist", 1, "playlist"),
            ("Play the second one from the top", 2, ""),
            ("Can you play the fourth one on the screen?", 4, ""),
            ("Play the first of these songs", 1, "song"),
            ("Play the second one, please", 2, ""),
        ):
            wish = O.wish(text)
            self.assertEqual((wish.title, wish.nth, wish.kind, wish.here), ("", nth, kind, True), text)

    def test_the_page_itself(self):
        for text, kind in (
            ("Play this playlist", "playlist"),
            ("Play this album", "album"),
            ("Play this", ""),
            ("Play this one", ""),
            ("Play it", ""),
            ("Play that one", ""),
            ("Play the playlist", "playlist"),
            ("Play all of these songs", "playlist"),
            ("Play all songs on this page", "playlist"),
            ("Play everything here", "playlist"),
            ("Play this whole list", "playlist"),
            ("Play the playlist on the screen", "playlist"),
        ):
            wish = O.wish(text)
            self.assertEqual((wish.title, wish.nth, wish.kind, wish.here), ("", 0, kind, True), text)

    def test_anything_will_do(self):
        for text, title, kind in (
            ("Play some music", "", ""),
            ("Play a song", "", "song"),
            ("Play any song", "", "song"),
            ("Play something", "", ""),
            ("Play something else", "", ""),
            ("Play any video", "", "video"),
            ("Play some music by Tara Quill", "Tara Quill", ""),
            ("Play a song by Tara Quill", "Tara Quill", "song"),
            ("Play some Tara Quill", "Tara Quill", ""),
            ("Play something by Tara Quill", "Tara Quill", ""),
        ):
            wish = O.wish(text)
            self.assertEqual((wish.title, wish.kind, wish.some, wish.here), (title, kind, True, False), text)

    def test_a_site_that_was_named(self):
        for text, title, site in (
            ("Play Midnight Rain on YouTube", "Midnight Rain", "youtube"),
            ("Play Midnight Rain on YouTube Music", "Midnight Rain", "youtube music"),
            ("Play Midnight Rain in Spotify", "Midnight Rain", "spotify"),
            ("Play Midnight Rain on YT music in Edge", "Midnight Rain", "youtube music"),
            ("Play Midnight Rain in the browser", "Midnight Rain", ""),
        ):
            wish = O.wish(text)
            self.assertEqual((wish.title, wish.site), (title, site), text)

    def test_what_is_no_wish_for_a_certain_thing(self):
        for text in (
            "Play",
            "Play music",
            "Play the music",
            "Play the song",
            "Play the video",
            "Play the next song",
            "Play the next one",
            "Play the previous one",
            "Play next",
            "Play it again",
            "Play that again",
            "Play the last song",
            "Open Midnight Rain",
            "Playlist",
            "What is playing?",
            "Play Midnight Rain and open Notepad",
            "Play Midnight Rain then pause it",
            "Play a game",
            "Play a game of chess",
            "Play a game with me",
            "Play Midnight Rain\nYou asked: which one?",
        ):
            self.assertIsNone(O.wish(text), text)


class Items(unittest.TestCase):
    """What can be played on a page, in the order in which it is read."""

    def seen(self, page):
        return [(e["title"], e["by"], e["kind"]) for e in O.items(page, AREA)]

    def test_a_playlist_on_youtube_music(self):
        self.assertEqual(
            self.seen(YTM_LIST),
            [
                ("Evening Walks", "", ""),
                ("Silver Lines", "Tara Quill, Lena Dov", "song"),
                ("Copper Moon (Duet)", "Omar Vey, Lena Dov", "song"),
                ("Paper Boats - Lyrical - Harbor | Omar Vey | Songs of Rain", "Lena Dov", "episode"),
                ("Hymn for the Morning", "Tara Quill", "song"),
                ("Twenty One Steps", "Ada Finch", "song"),
            ],
        )

    def test_the_start_page_of_youtube_music(self):
        self.assertEqual(
            self.seen(YTM_HOME),
            [
                ("90s Rainy Songs", "", "playlist"),
                ("00s Rainy Dance", "", "playlist"),
                ('Silver Lines (From "Harbor")', "Tara Quill, Omar Vey", "song"),
                ("Parsley", "Ada Finch", "song"),
            ],
        )

    def test_youtube_without_its_advertisements(self):
        self.assertEqual(
            self.seen(YT_RESULTS),
            [
                ("Calm Piano for Rain | 2 Hours of Soft Music | Café Sounds", "Quiet Room", "video"),
                ("night radio 📚 beats to study to", "Night Owl", "video"),
            ],
        )
        self.assertEqual(
            self.seen(YT_WATCH),
            [
                ("Tara Quill - Silver Lines (Lyric) ft. Omar Vey", "Tara Quill", "video"),
                ("Omar Vey, Lena Dov - Sunflower Field (From the Film: Into the Field)", "Omar Vey", "video"),
            ],
        )

    def test_spotify(self):
        self.assertEqual(
            self.seen(SPOTIFY_PAGE),
            [
                ("Silver Lines", "Tara Quill", "song"),
                ("Standing by You", "Tara Quill", "song"),
                ("Copper Moon", "Omar Vey", "song"),
                ("Parsley", "Ada Finch", "song"),
                ("This Is Tara Quill", "", "playlist"),
            ],
        )

    def test_pages_whose_play_buttons_have_no_name(self):
        self.assertEqual(
            self.seen(APPLE), [("Tara Quill Essentials", "Apple Music", "playlist"), ("Parsley", "Ada Finch", "song")]
        )
        self.assertEqual(
            self.seen(GAANA),
            [
                ("Hot Top 50", "", "playlist"),
                ("Rainy Top 50", "", "playlist"),
                ("Silver Lines", "Tara Quill", "song"),
                ("Parsley", "Ada Finch", "song"),
            ],
        )

    def test_others(self):
        self.assertEqual(
            self.seen(SAAVN),
            [
                ('Silver Lines (From "KING")', "Tara Quill, Omar Vey", "song"),
                ("Silver Lines", "Tara Quill, Omar Vey", "song"),
                ("Parsley", "Tara Quill, Omar Vey", "song"),
            ],
        )
        self.assertEqual(
            self.seen(SOUNDCLOUD), [("Silver Lines", "Tara Quill", "song"), ("Parsley Tea", "Ada Finch", "song")]
        )  # one cannot be played here
        self.assertEqual(
            self.seen(BANDCAMP), [("Silver Lines by Tara Quill", "", "album"), ("All Light by Omar Vey", "", "album")]
        )
        self.assertEqual(
            [e[0] for e in self.seen(VIMEO)], ["A QUIET HOUSE directed by Nora Pell", "LUIS I. KING OF the SHEEP"]
        )
        self.assertEqual(self.seen(NEWS), [])

    def test_the_play_button_is_pressed_where_there_is_one(self):
        def spot(page):
            return {e["title"]: (e["rect"], e["button"]) for e in O.items(page, AREA)}

        self.assertEqual(spot(SPOTIFY_PAGE)["Copper Moon"], ((986, 449, 40, 40), True))
        self.assertEqual(spot(YTM_HOME)["00s Rainy Dance"], ((786, 490, 41, 41), True))
        self.assertEqual(spot(APPLE)["Parsley"], ((1144, 243, 91, 90), True))
        self.assertEqual(
            spot(SPOTIFY_PAGE)["Parsley"], ((986, 505, 40, 40), True)
        )  # not the one of the singer to its left
        self.assertEqual(spot(GAANA)["Parsley"], ((736, 845, 72, 73), True))
        self.assertEqual(spot(GAANA)["Hot Top 50"], ((397, 597, 50, 50), True))  # it hangs over the edge of its picture
        self.assertEqual(spot(GAANA)["Rainy Top 50"], ((617, 597, 50, 50), True))
        self.assertEqual(spot(YT_RESULTS)["night radio 📚 beats to study to"], ((932, 640, 347, 27), False))
        self.assertEqual(spot(SOUNDCLOUD)["Parsley Tea"], ((778, 762, 41, 40), True))
        self.assertEqual(
            spot(BANDCAMP)["All Light by Omar Vey"], ((852, 453, 196, 195), True)
        )  # the whole picture is the button

    def test_what_lies_outside_the_window_is_not_on_the_screen(self):
        self.assertEqual(
            [e["title"] for e in O.items([*YTM_LIST, *song(9, "Far Below", ["Ada Finch"], 1400)], AREA)][-1],
            "Twenty One Steps",
        )


class Finding(unittest.TestCase):
    def find(self, page, text, title=""):
        return [e["title"] for e in O.find(O.items(page, AREA), O.wish(text), title)]

    def test_a_song_by_its_name(self):
        for text, title in (
            ("Play Silver Lines", "Silver Lines"),
            ("Play Copper Moon", "Copper Moon (Duet)"),
            ("Play copper moon duet", "Copper Moon (Duet)"),
            ("Play Paper Boats", "Paper Boats - Lyrical - Harbor | Omar Vey | Songs of Rain"),
            ("Play Silver Lines by Tara Quill", "Silver Lines"),
            ("Play Copper Moon by Lena Dov on the screen", "Copper Moon (Duet)"),
            ("Play 21 steps", "Twenty One Steps"),
            ("Play Evening Walks", "Evening Walks"),
        ):
            self.assertEqual(self.find(YTM_LIST, text, "Evening Walks"), [title], text)
        self.assertEqual(self.find(YT_WATCH, "Play Silver Lines"), ["Tara Quill - Silver Lines (Lyric) ft. Omar Vey"])
        self.assertEqual(
            self.find(YT_WATCH, "Play Sunflower Field"),
            ["Omar Vey, Lena Dov - Sunflower Field (From the Film: Into the Field)"],
        )
        self.assertEqual(self.find(SPOTIFY_PAGE, "Play Standing by You"), ["Standing by You"])

    def test_a_name_that_was_misheard(self):
        for text, title in (
            ("Play him for the morning", "Hymn for the Morning"),
            ("Play Him for the morning on the screen", "Hymn for the Morning"),
            ("Play Silber Lines", "Silver Lines"),
            ("Play Kopper Moon from this page", "Copper Moon (Duet)"),
        ):
            self.assertEqual(self.find(YTM_LIST, text), [title], text)

    def test_a_short_word_of_a_longer_name_may_be_misheard_too(self):
        page = [
            *YTM_LIST,
            *song(6, "Phir Mohabbat", ["Omar Vey"], 640),
            *song(7, "Our Song", ["Ada Finch"], 716),
            *song(8, "Midnight Train", ["Ada Finch"], 792),
        ]
        for text, title in (
            ("Playfair Mohabbat.", "Phir Mohabbat"),
            ("Play fair mohabat", "Phir Mohabbat"),
            ("Play silver lens", "Silver Lines"),
        ):
            self.assertEqual(self.find(page, text), [title], text)
        for text in (
            "Play Your Song",
            "Play Midnight Rain",
            "Play Mohabbat Mein",
        ):  # another song, not another spelling
            self.assertEqual(self.find(page, text), [], text)

    def test_what_is_not_there_is_not_found(self):
        for text in (
            "Play Midnight Rain",
            "Play Midnight Rain on the screen",
            "Play Silver Lines by Ada Finch",
            "Play Moon",
            "Play Steps",
            "Play Morning",
            "Play the ninth one",
        ):
            self.assertEqual(self.find(YTM_LIST, text), [], text)

    def test_a_part_of_the_name_is_enough_when_it_is_said_to_be_on_the_page(self):
        for text, title in (
            ("Play Copper on the screen", "Copper Moon (Duet)"),
            ("Play the one called Morning", "Hymn for the Morning"),
            ("Play Paper Boats Lyrical from this page", "Paper Boats - Lyrical - Harbor | Omar Vey | Songs of Rain"),
        ):
            self.assertEqual(self.find(YTM_LIST, text), [title], text)
        self.assertEqual(
            self.find(YT_RESULTS, "Play night radio"), ["night radio 📚 beats to study to"]
        )  # two words are clear, one is not
        self.assertEqual(self.find(YT_RESULTS, "Play night"), [])
        self.assertEqual(self.find(YT_RESULTS, "Play night on the screen"), ["night radio 📚 beats to study to"])

    def test_who_sings_is_enough(self):
        self.assertEqual(self.find(YTM_LIST, "Play Omar Vey"), ["Copper Moon (Duet)"])
        self.assertEqual(self.find(YTM_LIST, "Play some Omar Vey"), ["Copper Moon (Duet)"])
        self.assertEqual(self.find(YTM_LIST, "Play the one by Ada Finch"), ["Twenty One Steps"])
        self.assertEqual(self.find(SPOTIFY_PAGE, "Play the song by Omar Vey"), ["Copper Moon"])

    def test_by_its_place(self):
        for page, text, title in (
            (YTM_LIST, "Play the second one", "Copper Moon (Duet)"),
            (YTM_LIST, "Play the first song", "Silver Lines"),
            (YTM_LIST, "Play the last song in this list", "Twenty One Steps"),
            (YTM_LIST, "Play the third song", "Paper Boats - Lyrical - Harbor | Omar Vey | Songs of Rain"),
            (YTM_HOME, "Play the first song", 'Silver Lines (From "Harbor")'),
            (YTM_HOME, "Play the second one", "00s Rainy Dance"),
            (YTM_HOME, "Play the first playlist", "90s Rainy Songs"),
            (YT_RESULTS, "Play the first video", "Calm Piano for Rain | 2 Hours of Soft Music | Café Sounds"),
            (YT_RESULTS, "Play the second song", "night radio 📚 beats to study to"),
            (SPOTIFY_PAGE, "Play the third one", "Copper Moon"),
            (GAANA, "Play the second song", "Parsley"),
            (SAAVN, "Play the third song on the page", "Parsley"),
        ):
            self.assertEqual(self.find(page, text, "Evening Walks" if page is YTM_LIST else ""), [title], text)

    def test_the_whole_list(self):
        for text in ("Play this playlist", "Play this", "Play this album", "Play all songs on this page"):
            self.assertEqual(self.find(YTM_LIST, text, "Evening Walks"), ["Evening Walks"], text)
        self.assertEqual(
            self.find(YTM_LIST, "Play this playlist", "Evening Walks | Spotify Playlist"), ["Evening Walks"]
        )
        self.assertEqual(
            self.find(YTM_HOME, "Play this playlist", "YouTube Music"), ["90s Rainy Songs", "00s Rainy Dance"]
        )  # there are two: the person has to say which one
        self.assertEqual(self.find(YTM_HOME, "Play 90s Rainy Songs"), ["90s Rainy Songs"])

    def test_several_that_are_meant_as_much(self):
        twice = [*YTM_LIST, *song(6, "Silver Lines", ["Ada Finch"], 646)]
        self.assertEqual(self.find(twice, "Play Silver Lines"), ["Silver Lines", "Silver Lines"])
        self.assertEqual(
            [e["by"] for e in O.find(O.items(twice, AREA), O.wish("Play Silver Lines by Ada Finch"))], ["Ada Finch"]
        )
        again = [*YTM_LIST, *song(7, "Silver Lines", ["Tara Quill", "Lena Dov"], 646)]
        self.assertEqual(self.find(again, "Play Silver Lines"), ["Silver Lines"])  # the same song twice is one song
        self.assertEqual(
            self.find(SAAVN, "Play Silver Lines"), ["Silver Lines"]
        )  # its very name before the one with something added
        self.assertEqual(self.find(SAAVN, "Play Silver Lines from king"), ['Silver Lines (From "KING")'])

    def test_the_artist_in_front_of_every_title(self):
        videos = [
            row(LINK, f"{title} 4 minutes, 1 second", 932, 300 + 90 * n, 400, 40, f"{YT}watch?v=c{n}")
            for n, title in enumerate(
                (
                    "Tara Quill - Silver Lines (Official Video)",
                    "Tara Quill - Parsley",
                    "Ada Finch - Morning Bell",
                    "Omar Vey - Morning Bell",
                )
            )
        ]
        self.assertEqual(
            self.find(videos, "Play Tara Quill"), ["Tara Quill - Silver Lines (Official Video)"]
        )  # any song of hers will do
        self.assertEqual(
            self.find(videos, "Play Morning Bell"), ["Ada Finch - Morning Bell", "Omar Vey - Morning Bell"]
        )
        self.assertEqual(self.find(videos, "Play Morning Bell by Omar Vey"), ["Omar Vey - Morning Bell"])

    def test_anything(self):
        self.assertEqual(self.find(YTM_HOME, "Play a song"), ['Silver Lines (From "Harbor")'])
        self.assertEqual(
            self.find(YT_RESULTS, "Play any video"), ["Calm Piano for Rain | 2 Hours of Soft Music | Café Sounds"]
        )
        self.assertEqual(self.find(NEWS, "Play some music"), [])


class Player:
    """A browser with a player page in front. It has its own clock, and reacts to clicks and to the wheel."""

    def __init__(
        self,
        rows,
        title="YouTube Music",
        plays=None,
        below=(),
        late=0,
        exe="msedge.exe",
        address="https://player.example/",
        results=(),
        sent="unverified",
    ):
        self.rows, self.title, self.plays, self.below, self.late = rows, title, plays or {}, list(below), late
        self.address, self.results, self.sent, self.searched, self.paused = address, list(results), sent, [], []
        self.now, self.pressed, self.turned, self.media, self.soon, self.told = 0.0, [], 0, [], [], []
        self.win = wu.Window(
            7, title + " - Microsoft Edge", "Chrome_WidgetWin_1", 1007, exe, (AREA[0], AREA[1], AREA[2], AREA[3])
        )
        self.stop_at = self.banner = None
        self.meanwhile = []  # changes of the page while the pointer is on its way
        self.guessing = 0.0  # until then the browser says only that the page is there
        self.lights = 0  # how much another picture a control becomes when the pointer comes
        self.asks, self.alone = (
            [],
            False,
        )  # a question that lies over the page. `alone`: Windows then tells of nothing else
        self.unseen = ()  # names of controls that show only under the pointer: the browser names what is around them

    def look(self, win, limit=6000, states=False):
        rows = [] if self.now < self.late or self.asks and self.alone else self.rows
        moved = (
            [
                dict(e, rect=(e["rect"][0], e["rect"][1] - 120 * self.turned, *e["rect"][2:]))
                for e in [*rows, *self.below]
            ]
            if self.turned
            else rows
        )
        return [
            dict(
                kind=50030,
                title=self.title,
                rect=(152, 120, 1356, 808),
                enabled=True,
                selected=False,
                value=self.address,
            ),
            *moved,
            *self.asks,
        ]

    def at(self, win, x, y):
        """What a click there would reach: a banner lies over everything else, and it does not scroll."""
        if self.now < self.guessing:
            return dict(self.look(win)[0], kind=50030)
        for over in ([self.banner] if self.banner else [], self.asks):
            if hit := [e for e in over if names._inside((x, y, 1, 1), e["rect"])]:
                return min(hit, key=lambda e: e["rect"][2] * e["rect"][3])
        hit = [
            e for e in self.look(win)[1:] if names._inside((x, y, 1, 1), e["rect"]) and e["title"] not in self.unseen
        ]
        return min(hit, key=lambda e: e["rect"][2] * e["rect"][3]) if hit else None

    def click(self, emit, stopped, *, point, validate, expect_exe, stale_diff=30.0, **more):
        if self.meanwhile:
            self.meanwhile.pop(0)(self)
        if not validate(self.win):
            return dict(ok=False, why="Result changed", stale=True)
        lights, self.lights = self.lights, 0
        if lights > stale_diff:
            return dict(ok=False, why="Target changed before click", stale=True)
        name = (self.at(self.win, *point) or dict(title=""))["title"]
        self.pressed.append(name)
        for after, what in self.plays.get(name, ()):
            self.soon.append((self.now + after, what))
        return dict(ok=True)

    def happen(self):
        for when, what in [one for one in self.soon if one[0] <= self.now]:
            self.soon.remove((when, what))
            what(self)

    def sleep(self, seconds):
        self.now += seconds
        self.happen()

    def wheel(self, notches):
        self.turned += notches

    def sessions(self):
        self.happen()
        return [dict(one) for one in self.media]

    def control(self, action):
        self.paused += [one["title"] for one in self.media if one["state"] == "Playing"] if action == "pause" else []
        for one in self.media:
            one["state"] = {"play": "Playing", "pause": "Paused"}[action]

    def search(self, plan):
        """The browser goes to the address of a search. Its results come a moment later."""
        self.searched.append(plan.url)

        def loaded(player):
            player.address, player.rows, player.title = plan.url, player.results, "Results"

        self.soon.append((self.now + 1, loaded))
        return dict(status=self.sent, summary="Search submitted")

    def whole(self, text, **more):
        return O.carry_out(
            O.wish(text),
            lambda ev, **k: self.told.append((ev, k)),
            lambda: self.stop_at is not None and self.now >= self.stop_at,
            search=self.search,
            **more,
        )

    def __enter__(self):
        clock = SimpleNamespace(monotonic=lambda: self.now, sleep=self.sleep)
        self.patches = [
            patch.object(uia, "on_screen", self.look),
            patch.object(uia, "at", self.at, create=True),
            patch.object(wu, "foreground", lambda: self.win),
            patch.object(wu, "protected_reason", lambda win: ""),
            patch.object(ground, "grounded_click", self.click),
            patch.object(wu, "glide", lambda *a, **k: True),
            patch.object(window_actions, "wheel", self.wheel),
            patch.object(nowplaying, "sessions", self.sessions),
            patch.object(O, "time", clock),
            patch.object(nowplaying, "control", self.control),
            patch.object(wu, "window_at", lambda x, y: self.win),
        ]
        for one in self.patches:
            one.start()
        return self

    def __exit__(self, *_):
        for one in self.patches:
            one.stop()

    def play(self, text, **more):
        return O.play(
            O.wish(text),
            lambda ev, **k: self.told.append((ev, k)),
            lambda: self.stop_at is not None and self.now >= self.stop_at,
            **more,
        )


def starts(title, by="", state="Playing"):
    return lambda player: setattr(player, "media", [dict(title=title, artist=by, state=state, source="MSEdge")])


def shows(*rows, title=""):
    def change(player):
        player.rows, player.title = list(rows), title or player.title

    return change


class Playing(unittest.TestCase):
    def test_it_is_played_there_and_the_player_confirms_it(self):
        with Player(
            YTM_LIST,
            plays={
                "Play Copper Moon (Duet) - Omar Vey - 4 minutes, 1 second": [
                    (1.2, starts("Copper Moon (Duet)", "Omar Vey & Lena Dov"))
                ]
            },
        ) as player:
            result = player.play("Play Copper Moon")
        self.assertEqual(
            (result["status"], result["summary"]), ("done", "Playing Copper Moon (Duet) by Omar Vey & Lena Dov.")
        )
        self.assertEqual(len(player.pressed), 1)

    def test_a_plain_wish_that_is_not_on_the_page_is_left_to_the_search(self):
        with Player(YTM_LIST) as player:
            self.assertIsNone(player.play("Play Midnight Rain"))
        self.assertEqual((player.pressed, player.turned), ([], 0))

    def test_said_to_be_on_the_screen_and_not_there(self):
        with Player(YTM_LIST) as player:
            result = player.play("Play Midnight Rain on the screen")
        self.assertEqual(
            (result["status"], result["summary"]),
            ("asked", "I can't find “Midnight Rain” on this page. Shall I search for it?"),
        )
        self.assertEqual(
            (player.pressed, player.turned), ([], 0)
        )  # it has looked further down, and is back where it was

    def test_a_little_further_down(self):
        below = song(9, "Far Below", ["Ada Finch"], 1400)
        with Player(
            YTM_LIST, below=below, plays={below[0]["title"]: [(0.5, starts("Far Below", "Ada Finch"))]}
        ) as player:
            result = player.play("Play Far Below from this page")
        self.assertEqual(
            (result["status"], result["summary"], player.pressed),
            ("done", "Playing Far Below by Ada Finch.", [below[0]["title"]]),
        )

    def test_several_are_asked_about(self):
        with Player([*YTM_LIST, *song(6, "Silver Lines", ["Ada Finch"], 646)]) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(result["status"], "many")
        self.assertEqual(
            result["summary"],
            "I see “Silver Lines” 2 times: number 1 by Tara Quill, Lena Dov, number 2 by Ada Finch. Which one do you mean?",
        )
        self.assertEqual(
            [(e["rect"], e["request"]) for e in result["rows"]],
            [((861, 266, 33, 32), "Play number 1 on this page"), ((861, 646, 33, 32), "Play number 6 on this page")],
        )
        self.assertEqual(player.pressed, [])

    def test_this_when_there_is_more_than_one(self):
        with Player(YTM_HOME) as player:
            result = player.play("Play this playlist")
        self.assertEqual(
            (result["status"], result["summary"]),
            ("many", "I see several: number 1 90s Rainy Songs, number 2 00s Rainy Dance. Which one do you mean?"),
        )

    def test_nothing_is_claimed_that_does_not_play(self):
        press = "Play Silver Lines - Tara Quill - 4 minutes, 1 second"
        with Player(YTM_LIST) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"]),
            ("unverified", "I pressed play for “Silver Lines” once, but nothing is playing yet."),
        )
        with Player(YTM_LIST, plays={press: [(1, starts("Something Else", "Nobody"))]}) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"]),
            ("unverified", "I pressed play for “Silver Lines”, but “Something Else” is playing."),
        )
        with Player(
            YTM_LIST,
            plays={
                press: [
                    (
                        1,
                        shows(
                            *YTM_LIST,
                            row(TEXT, "Start listening with a free account", 600, 400, 300, 40),
                            row(BUTTON, "Sign up free", 600, 460, 200, 40),
                            row(BUTTON, "Log in", 600, 520, 200, 40),
                        ),
                    )
                ]
            },
        ) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"]),
            ("unverified", "This page wants you to sign in before it plays “Silver Lines”."),
        )
        self.assertEqual(player.pressed, [press])
        self.assertLess(player.now, 6)

    def test_a_page_that_only_offers_to_sign_in(self):
        """Many pages say so beside the player, and play all the same."""
        press = "Play Silver Lines - Tara Quill - 4 minutes, 1 second"
        with Player(
            YTM_LIST,
            plays={
                press: [
                    (0.3, shows(*YTM_LIST, row(BUTTON, "Sign in to save this queue", 600, 400, 300, 40))),
                    (2.4, starts("Silver Lines", "Tara Quill")),
                ]
            },
        ) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual((result["status"], result["summary"]), ("done", "Playing Silver Lines by Tara Quill."))

    def test_an_advertisement_may_come_first(self):
        name = YT_WATCH[4]["title"]
        with Player(
            YT_WATCH,
            plays={
                name: [
                    (1, starts("Fresh Soap", "")),
                    (6, starts("Tara Quill - Silver Lines (Lyric) ft. Omar Vey", "Tara Quill")),
                ]
            },
        ) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"]), ("done", "Playing Tara Quill - Silver Lines (Lyric) ft. Omar Vey.")
        )

    AD = [row(TEXT, "Sponsored 1 of 2 ·", 471, 656, 98, 15), row(BUTTON, "My Ad Center", 599, 649, 14, 29)]

    def advertised(
        self,
        seconds,
        skip=0,
        address="watch?v=a1&list=L1",
        press="Play Silver Lines - Tara Quill - 4 minutes, 1 second",
    ):
        """The song that was pressed is in the player, but an advertisement comes first. `skip`: when the button for that appears."""

        def begins(player):
            starts("Fresh Soap", "Soap Works")(player)
            player.address = YTM + address
            player.rows = [*YTM_LIST, *self.AD]

        def ends(player):
            if any(one["title"] == "Fresh Soap" for one in player.media):
                starts("Silver Lines", "Tara Quill")(player)
                player.rows = YTM_LIST

        def button(player):
            player.rows = [*player.rows, row(BUTTON, "Skip", 989, 604, 86, 37)]

        return Player(
            YTM_LIST,
            address=YTM + "playlist?list=L1",
            plays={press: [(1, begins), (seconds, ends), *([(skip, button)] if skip else [])], "Skip": [(0.4, ends)]},
        )

    def test_a_long_advertisement(self):
        """It is watched until the song is there. Whoever wants something else in the meantime need not wait for that."""
        with self.advertised(41) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual((result["status"], result["summary"]), ("done", "Playing Silver Lines by Tara Quill."))
        self.assertEqual(
            [k["summary"] for ev, k in player.told if ev == "free"],
            ["An advertisement comes first, then “Silver Lines”."],
        )
        self.assertLess(player.now, 43)

    def test_the_skip_button_of_an_advertisement(self):
        with self.advertised(80, skip=6) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual((result["summary"], player.pressed[1:]), ("Playing Silver Lines by Tara Quill.", ["Skip"]))
        self.assertLess(player.now, 9)

    def test_an_advertisement_that_does_not_end(self):
        with self.advertised(300) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"]), ("done", "An advertisement comes first, then “Silver Lines”.")
        )
        self.assertLess(player.now, 100)

    def test_an_advertisement_before_something_unknown(self):
        """The address does not say that the song is in the player."""
        with self.advertised(300, address="") as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"]),
            (
                "unverified",
                "I pressed play for “Silver Lines”. An advertisement is playing, so I can't tell yet whether it comes next.",
            ),
        )
        self.assertEqual([ev for ev, k in player.told if ev == "free"], [])

    def test_an_advertisement_is_not_the_first_song_of_a_list(self):
        with self.advertised(20, press="Play Evening Walks") as player:
            result = player.play("Play this playlist")
        self.assertEqual(
            (result["status"], result["summary"]), ("done", "Playing Evening Walks, now Silver Lines by Tara Quill.")
        )
        self.assertEqual(
            [k["summary"] for ev, k in player.told if ev == "free"],
            ["An advertisement comes first, then “Evening Walks”."],
        )

    def test_a_list_plays_when_the_music_changes(self):
        with Player(
            YTM_LIST, title="Evening Walks", plays={"Play Evening Walks": [(1, starts("Silver Lines", "Tara Quill"))]}
        ) as player:
            starts("Old Song", "Nobody")(player)
            result = player.play("Play this playlist")
        self.assertEqual(
            (result["status"], result["summary"]), ("done", "Playing Evening Walks, now Silver Lines by Tara Quill.")
        )

    def test_a_link_that_only_opens_the_page_of_the_song(self):
        page = [row(TEXT, "Silver Lines", 300, 200, 300, 50), row(BUTTON, "Play Silver Lines", 300, 300, 80, 80)]
        link = row(LINK, "Silver Lines", 300, 300, 200, 20, "https://songs.example/song/silver-lines")
        with Player(
            [link],
            title="Songs",
            plays={
                "Silver Lines": [(0.6, shows(*page, title="Silver Lines | Songs"))],
                "Play Silver Lines": [(0.5, starts("Silver Lines", "Tara Quill"))],
            },
        ) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"], player.pressed),
            ("done", "Playing Silver Lines by Tara Quill.", ["Silver Lines", "Play Silver Lines"]),
        )

    def test_what_plays_already_is_not_started_again(self):
        with Player(YTM_LIST) as player:
            starts("Silver Lines", "Tara Quill")(player)
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"], player.pressed), ("done", "Silver Lines is already playing.", [])
        )

    def test_a_player_that_waits(self):
        with Player(
            YTM_LIST,
            plays={
                "Play Silver Lines - Tara Quill - 4 minutes, 1 second": [
                    (1, starts("Silver Lines", "Tara Quill", "Paused"))
                ]
            },
        ) as player:
            result = player.play("Play Silver Lines")
        self.assertEqual((result["status"], result["summary"]), ("done", "Playing Silver Lines by Tara Quill."))

    def test_a_banner_over_the_song(self):
        banner = row(TEXT, "We use cookies to improve your experience", 152, 560, 1356, 368)
        press = "Play Twenty One Steps - Ada Finch - 4 minutes, 1 second"
        with Player(YTM_LIST, plays={press: [(1, starts("Twenty One Steps", "Ada Finch"))]}) as player:
            player.banner = banner
            result = player.play("Play Twenty One Steps")  # it is moved out from under the banner first
        self.assertEqual((result["status"], player.pressed), ("done", [press]))
        with Player(YTM_LIST) as player:
            player.banner = dict(banner, rect=(152, 120, 1356, 808))
            result = player.play("Play Twenty One Steps")
        self.assertEqual(
            (result["status"], result["summary"], player.pressed),
            (
                "failed",
                "Something on the page lies over “Twenty One Steps”: “We use cookies to improve your experience”. It has to be closed first.",
                [],
            ),
        )

    COOKIES = [
        row(TEXT, "This site stores data on your device", 152, 120, 1356, 808),
        row(BUTTON, "I accept", 1223, 653, 220, 49),
        row(BUTTON, "Reject all", 1223, 701, 220, 49),
        row(BUTTON, "Manage preferences, Opens the preference center dialog", 1223, 749, 220, 49),
    ]

    def test_a_question_about_cookies(self):
        """It is refused, and then the song is played."""
        for alone in (False, True):
            with (
                self.subTest(alone=alone),
                Player(
                    YTM_LIST,
                    plays={
                        "Reject all": [(0.3, lambda one: setattr(one, "asks", []))],
                        SILVER: [(0.5, starts("Silver Lines", "Tara Quill"))],
                    },
                ) as player,
            ):
                player.asks, player.alone = self.COOKIES, alone
                result = player.play("Play Silver Lines")
                self.assertEqual(
                    (result["summary"], player.pressed), ("Playing Silver Lines by Tara Quill.", ["Reject all", SILVER])
                )
                self.assertLess(player.now, 5)

    def test_a_question_about_cookies_that_does_not_go_away(self):
        for alone in (False, True):
            with self.subTest(alone=alone), Player(YTM_LIST) as player:
                player.asks, player.alone = self.COOKIES, alone
                result = player.play("Play Silver Lines on this page")
                self.assertEqual(
                    (result and result["status"], player.pressed),
                    (None if alone else "failed", ["Reject all"]),
                    "nothing else is told of: that is for somebody who sees the page",
                )

    def test_a_question_that_is_not_in_the_way_stays(self):
        with Player(YTM_LIST, plays={SILVER: [(0.5, starts("Silver Lines", "Tara Quill"))]}) as player:
            player.asks = [
                row(BUTTON, "Accept all", 1200, 860, 120, 40),
                row(BUTTON, "Necessary cookies only", 1330, 860, 170, 40),
            ]
            player.play("Play Silver Lines")
        self.assertEqual(player.pressed, [SILVER])

    def test_a_button_that_shows_only_under_the_pointer(self):
        """Until the pointer comes, the browser names the line around it, and that is no banner over it."""
        line = "Play Silver Lines by Tara Quill Silver Lines Tara Quill Add to Liked Songs 4:27"
        with Player(SPOTIFY_PAGE, "Spotify", plays={line: [(1, starts("Silver Lines", "Tara Quill"))]}) as player:
            player.unseen = ("Play Silver Lines by Tara Quill",)
            result = player.play("Play Silver Lines")
        self.assertEqual(
            (result["status"], result["summary"], player.pressed),
            ("done", "Playing Silver Lines by Tara Quill.", [line]),
        )
        found = [
            row(BUTTON, "Play Silver Lines by Tara Quill", 986, 337, 40, 40),
            row(DATA, line, 994, 330, 289, 54),
            row(LINK, "Silver Lines", 1050, 340, 90, 18, "https://open.spotify.com/track/s1"),
            row(BUTTON, "Play Evening Walks by Tara Quill", 986, 393, 40, 40),
            row(LINK, "Evening Walks", 1050, 396, 90, 18, "https://open.spotify.com/track/s2"),
        ]
        with Player(
            found, "Spotify", plays={line: [(1, starts("Silver Lines", "Tara Quill"))]}
        ) as player:  # the button stands out a little on the left
            player.unseen = ("Play Silver Lines by Tara Quill",)
            self.assertEqual(player.play("Play Silver Lines")["summary"], "Playing Silver Lines by Tara Quill.")
        with Player(SPOTIFY_PAGE, "Spotify") as player:
            player.unseen = ("Play Silver Lines by Tara Quill",)
            player.banner = row(
                DATA, "Now playing: Silver Lines by Tara Quill", 152, 120, 1356, 808
            )  # that names the song as well
            result = player.play("Play Silver Lines")
        self.assertEqual((result["status"], player.pressed), ("failed", []))

    def test_a_song_that_lights_up_under_the_pointer(self):
        """Only its picture changes. What lies there was asked for by its name, so no second try is needed."""
        with Player(YTM_LIST, plays={SILVER: [(0.5, starts("Silver Lines", "Tara Quill"))]}) as player:
            player.play("Play Silver Lines")
            calm = player.now
        with Player(YTM_LIST, plays={SILVER: [(0.5, starts("Silver Lines", "Tara Quill"))]}) as player:
            player.lights = 80
            self.assertEqual(player.play("Play Silver Lines")["status"], "done")
        self.assertAlmostEqual(player.now, calm)

    def test_the_first_answer_about_a_place_is_only_a_guess(self):
        """A browser says at first that only the page lies there, and knows better some hundredths of a second later."""
        with Player(YTM_LIST, plays={SILVER: [(0.5, starts("Silver Lines", "Tara Quill"))]}) as player:
            player.guessing = 0.4
            result = player.play("Play the first song")
        self.assertEqual(
            (result["summary"], player.pressed, player.turned), ("Playing Silver Lines by Tara Quill.", [SILVER], 0)
        )

    def test_a_page_that_is_still_loading(self):
        with Player(
            YTM_LIST,
            late=2.5,
            plays={
                "Play Copper Moon (Duet) - Omar Vey - 4 minutes, 1 second": [
                    (1, starts("Copper Moon (Duet)", "Omar Vey"))
                ]
            },
        ) as player:
            self.assertEqual(player.play("Play the second song")["status"], "done")

    def test_a_page_without_anything_to_play(self):
        with Player(NEWS) as player:
            self.assertIsNone(player.play("Play the second one"))  # somebody else has to look at it
            self.assertIsNone(player.play("Play Midnight Rain"))
        self.assertEqual(player.pressed, [])

    def test_stop(self):
        with Player(YTM_LIST) as player:
            player.stop_at = 1.0
            self.assertEqual(player.play("Play Silver Lines")["status"], "stopped")

    def test_the_list_is_no_song_also_when_the_title_of_the_page_does_not_name_it(self):
        """While something plays, the tab bears the name of the song."""
        items = O.items(YTM_LIST, AREA)
        for page in ("YouTube Music", "Copper Moon (Duet) - YouTube Music"):
            self.assertEqual(
                [e["title"] for e in O.find(items, O.wish("Play the first song"), page)], ["Silver Lines"], page
            )
            self.assertEqual(
                [e["title"] for e in O.find(items, O.wish("Play this playlist"), page)], ["Evening Walks"], page
            )
            self.assertEqual(
                [e["title"] for e in O.find(items, O.wish("Play some music"), page)], ["Silver Lines"], page
            )

    def test_the_results_of_a_search(self):
        """The search knows best what was meant: the first that fits is played, nobody is asked."""
        wanted = song(6, "Silver Lines", ["Ada Finch"], 646)
        for text, page, press, title in (
            (
                "Play Silver Lines",
                [*YTM_LIST, *wanted],
                "Play Silver Lines - Tara Quill - 4 minutes, 1 second",
                "Silver Lines",
            ),
            (
                "Play relaxing evening sounds",
                YTM_LIST,
                "Play Silver Lines - Tara Quill - 4 minutes, 1 second",
                "Silver Lines",
            ),
        ):
            with Player(page, late=1.5, plays={press: [(1, starts(title, "Tara Quill"))]}) as player:
                result = O.top(O.wish(text), lambda ev, **k: None, lambda: False, url="https://player.example/")
            said = (
                "Playing Silver Lines by Tara Quill."
                if title in text
                else "Playing the first result for “relaxing evening sounds”: Silver Lines by Tara Quill."
            )
            self.assertEqual((result["status"], result["summary"], player.pressed), ("done", said, [press]), text)
        with Player(NEWS) as player:
            result = O.top(
                O.wish("Play Silver Lines"), lambda ev, **k: None, lambda: False, url="https://player.example/"
            )
        self.assertEqual(
            (result["status"], result["summary"]),
            ("failed", "I searched for “Silver Lines”, but found nothing to play."),
        )


SILVER = "Play Silver Lines - Tara Quill - 4 minutes, 1 second"
MUSIC, VIDEOS = "https://music.youtube.com/search?q=", "https://www.youtube.com/results?search_query="


class Whole(unittest.TestCase):
    """The page in front first, then a search, then the check of what really plays."""

    def test_on_the_page_nothing_is_searched(self):
        for text in ("Play Silver Lines", "Play Silver Lines on the screen", "Play the first song"):
            with Player(
                YTM_LIST, plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]}, address=YTM + "playlist?list=L1"
            ) as player:
                self.assertEqual(player.whole(text)["summary"], "Playing Silver Lines by Tara Quill.", text)
            self.assertEqual(player.searched, [], text)

    def test_not_on_the_page_it_is_searched_where_the_person_is(self):
        for address, url in (
            (YTM, MUSIC),
            (YT + "watch?v=w1", VIDEOS),
            ("https://news.example/today", MUSIC),
            (SPOTIFY + "playlist/3", SPOTIFY + "search/"),
        ):
            for page in (YTM_HOME, NEWS):
                with Player(
                    page, address=address, results=YTM_LIST, plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]}
                ) as player:
                    self.assertEqual(
                        player.whole("Play Silver Lines by Tara Quill" if page is NEWS else "Play Copper Moon")[
                            "status"
                        ],
                        "done" if page is NEWS else "unverified",
                        address,
                    )
                wanted = "Silver Lines by Tara Quill" if page is NEWS else "Copper Moon"
                self.assertEqual(player.searched, [url + wanted.replace(" ", "%20" if "spotify" in url else "+")])

    def test_a_result_that_is_something_else_is_called_that(self):
        """“Two milg” brought a song of another name. That was played and told as if it had been asked for."""
        for text, summary in (
            ("Play two milg", "Playing the first result for “two milg”: Silver Lines by Tara Quill."),
            ("Play Tara Quill", "Playing Silver Lines by Tara Quill."),
            ("Play the silver lines song", "Playing Silver Lines by Tara Quill."),
            ("Play some music", "Playing Silver Lines by Tara Quill."),
        ):
            with Player(
                NEWS,
                address="https://news.example/",
                results=YTM_LIST,
                plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]},
            ) as player:
                result = player.whole(text)
            self.assertEqual((result["status"], result["summary"]), ("done", summary), text)

    def test_results_that_are_still_being_built(self):
        """The first result was gone when it was about to be pressed: nothing was pressed, so the page is looked at again."""
        other = [*TOP, *song(8, "Silver Lines (Prospect Edition)", ["Tara Quill"], 300)]
        with Player(
            NEWS,
            address="https://news.example/",
            results=other,
            plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]},
        ) as player:
            player.meanwhile = [shows(*YTM_LIST)]
            result = player.whole("Play Silver Lines")
        self.assertEqual((result["summary"], player.pressed), ("Playing Silver Lines by Tara Quill.", [SILVER]))

    def test_a_named_site_and_a_video(self):
        for text, url in (
            ("Play Silver Lines on YouTube", VIDEOS + "Silver+Lines"),
            ("Play Silver Lines on YouTube Music", MUSIC + "Silver+Lines"),
            ("Play the video Silver Lines", VIDEOS + "Silver+Lines"),
            ("Play a video about calm rain", VIDEOS + "calm+rain"),
            ("Play Silver Lines", MUSIC + "Silver+Lines"),
        ):
            with Player(
                NEWS,
                address="https://news.example/",
                results=YTM_LIST,
                plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]},
            ) as player:
                player.whole(text)
            self.assertEqual(player.searched, [url], text)

    def test_another_site_was_named_than_the_one_in_front(self):
        """The song is on the page, but it was asked for somewhere else."""
        with Player(YTM_LIST, address=YTM + "playlist?list=L1", results=YT_WATCH) as player:
            player.whole("Play Silver Lines on YouTube")
        self.assertEqual((player.searched, player.pressed), ([VIDEOS + "Silver+Lines"], [YT_WATCH[4]["title"]]))

    def test_what_plays_elsewhere_is_paused_first(self):
        with Player(
            NEWS,
            address="https://news.example/",
            results=YTM_LIST,
            plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]},
        ) as player:
            starts("Old Song", "Nobody")(player)
            self.assertEqual(player.whole("Play Silver Lines")["status"], "done")
        self.assertEqual(player.paused, ["Old Song"])

    def test_some_music(self):
        with Player(
            NEWS,
            address="https://news.example/",
            results=YTM_LIST,
            plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]},
        ) as player:
            self.assertEqual(player.whole("Play some music")["summary"], "Playing Silver Lines by Tara Quill.")
        self.assertEqual(player.searched, [YTM])

    def test_pointing_at_a_page_with_nothing_to_play_is_for_somebody_else(self):
        for text in ("Play the second one", "Play this playlist", "Play it"):
            with Player(NEWS[:3], address="https://news.example/") as player:  # headlines, and no video
                self.assertIsNone(player.whole(text), text)
            self.assertEqual(player.searched, [])

    def test_a_movie_or_an_episode_is_not_looked_for_on_a_music_site(self):
        for text in (
            "Play the movie Silver Lines",
            "Play the latest episode of Harbor Talk",
            "Play an episode of Harbor Talk",
        ):
            with Player(NEWS, address="https://news.example/") as player:
                self.assertIsNone(player.whole(text), text)
            self.assertEqual(player.searched, [])

    def test_a_search_that_failed(self):
        with Player(NEWS, address="https://news.example/", sent="failed") as player:
            self.assertEqual(player.whole("Play Silver Lines"), dict(status="failed", summary="Search submitted"))
        self.assertEqual(player.pressed, [])

    def test_the_video_of_the_page_itself(self):
        """On a page with a player of its own "the video" is that one, not one of the list beside it."""
        for text in ("Play this video", "Play it", "Play the video on this page"):
            with Player(
                YT_WATCH,
                title="Morning Fog - YouTube",
                address=YT + "watch?v=w9",
                plays={"Play": [(1, starts("Morning Fog", "Quiet Room"))]},
            ) as player:
                self.assertEqual(player.whole(text)["summary"], "Playing Morning Fog by Quiet Room.", text)
            self.assertEqual(player.pressed, ["Play"])
        with Player(YT_WATCH, title="Morning Fog - YouTube", address=YT + "watch?v=w9") as player:
            self.assertEqual(
                player.whole("Play this video")["summary"], "I pressed play once, but nothing is playing yet."
            )
        article = [*NEWS[:3], row(BUTTON, "Play video", 700, 300, 60, 60)]
        with Player(
            article, address="https://news.example/today", plays={"Play video": [(1, starts("Storm", "News"))]}
        ) as player:
            self.assertEqual(player.whole("Play this video")["summary"], "Playing Storm by News.")

    def test_what_needs_no_model(self):
        for text in (
            "Play Midnight Rain",
            "Play the second one",
            "Play Midnight Rain on the screen",
            "Play this playlist",
            "Play some jazz",
            "Play something by Tara Quill",
        ):
            self.assertTrue(O.clear(text), text)
        for text in (
            "Play it",
            "Play this",
            "Play that one",
            "Play",
            "Play the next song",
            "Open Midnight Rain",
            "Play Midnight Rain and open Notepad",
        ):
            self.assertFalse(O.clear(text), text)  # what “it” is, somebody has to know who heard the words before


class Process(unittest.TestCase):
    """The task process: it is told the words, and gives back what became of them."""

    def play(self, player, text, **more):
        from ffdrive import host

        args = SimpleNamespace(text=text, mode="drive", ui_pid=0, focus_hwnd=0, stale_diff=30.0, new_page=False, **more)
        ctl = SimpleNamespace(stop=SimpleNamespace(is_set=lambda: False), flight=None, auto_verified=False)
        with (
            patch.object(host, "arm_hooks", lambda ctl: None),
            patch.object(router.Router, "run", lambda self, plan: player.search(plan)),
            patch.object(wu, "input_desktop", lambda: "Default"),
        ):
            return host.play(args, ctl)

    def test_from_the_words_to_the_music(self):
        for text, address, page in (
            ("Play Silver Lines on the screen", YTM + "playlist?list=L1", YTM_LIST),
            ("Can you play Silver Lines please?", "https://news.example/", NEWS),
            ("Open YouTube Music and play Silver Lines", "https://news.example/", NEWS),
        ):
            with Player(
                page, address=address, results=YTM_LIST, plays={SILVER: [(1, starts("Silver Lines", "Tara Quill"))]}
            ) as player:
                self.assertEqual(self.play(player, text)["summary"], "Playing Silver Lines by Tara Quill.", text)
            self.assertEqual(player.searched, [] if page is YTM_LIST else [MUSIC + "Silver+Lines"])

    def test_the_answer_to_whether_it_shall_be_searched_for(self):
        asked = "Play Midnight Rain on the screen\nYou asked: I can't find “Midnight Rain” on this page. Shall I search for it?\nThe user answered: "
        for answer, searched, summary in (
            ("Yes, please.", [MUSIC + "Midnight+Rain"], "Playing Midnight Rain by Ada Finch."),
            ("Yes, search for it.", [MUSIC + "Midnight+Rain"], "Playing Midnight Rain by Ada Finch."),
            ("Search for it.", [MUSIC + "Midnight+Rain"], "Playing Midnight Rain by Ada Finch."),
            ("No, don't search for it.", [], "Okay, I left it."),
            ("no", [], "Okay, I left it."),
            ("Play Silver Lines", [], "Playing Silver Lines by Tara Quill."),
        ):
            rain = song(1, "Midnight Rain", ["Ada Finch"], 266)
            with Player(
                YTM_LIST,
                address=YTM,
                results=rain,
                plays={
                    SILVER: [(1, starts("Silver Lines", "Tara Quill"))],
                    rain[0]["title"]: [(1, starts("Midnight Rain", "Ada Finch"))],
                },
            ) as player:
                self.assertEqual(self.play(player, asked + answer)["summary"], summary, answer)
            self.assertEqual(player.searched, searched, answer)

    def test_other_requests_are_not_touched(self):
        for text in ("Open Notepad", "Play", "Pause the music", "Play the next song"):
            with Player(YTM_LIST) as player:
                self.assertIsNone(self.play(player, text), text)


class Routes(unittest.TestCase):
    def test_the_words_that_point_are_no_search(self):
        for text in (
            "Play Midnight Rain on the screen",
            "Play Midnight Rain from this page",
            "Play the song called Midnight Rain here",
            "Play the second one",
            "Play this playlist",
            "Play it",
        ):
            self.assertIsNone(router.parse(text), text)

    def test_a_plain_one_is_searched_as_before(self):
        for text, play, url in (
            ("Play Midnight Rain", "Midnight Rain", MUSIC + "Midnight+Rain"),
            ("play the song Midnight Rain", "Midnight Rain", MUSIC + "Midnight+Rain"),
            (
                "Can you play Midnight Rain by Tara Quill please",
                "Midnight Rain by Tara Quill",
                MUSIC + "Midnight+Rain+by+Tara+Quill",
            ),
            ("play Midnight Rain on youtube", "Midnight Rain", VIDEOS + "Midnight+Rain"),
            ("open youtube music and play midnight rain", "midnight rain", MUSIC + "midnight+rain"),
            ("Play Midnight Rain in Edge", "Midnight Rain", MUSIC + "Midnight+Rain"),
        ):
            plan = router.parse(text)
            self.assertEqual((plan.play, plan.url), (play, url), text)


class FullScreen(unittest.TestCase):
    """What should fill the screen is the video on the page. Only without one it is the window."""

    FULL = row(BUTTON, "Full screen (f)", 1032, 662, 48, 41)

    def fills(self, rows, already=False, **plays):
        """-> what was pressed, and what came of it"""
        player = Player(
            rows,
            plays={
                name.replace("_", " "): [(0.4, lambda one: setattr(one, "large", True))]
                for name in plays.get("grow", ())
            },
        )
        player.large = already
        with player, patch.object(O, "_fills", lambda win: player.large):
            return player.pressed, O.full(player.win, lambda *a, **k: None, lambda: False)

    def test_the_button_of_the_player(self):
        self.assertEqual(
            self.fills([*YT_WATCH, self.FULL], grow=["Full screen (f)"]),
            (["Full screen (f)"], (True, "The video fills the screen.")),
        )

    def test_the_button_has_many_names(self):
        for name in (
            "Full screen",
            "Fullscreen",
            "Enter full screen",
            "Enter fullscreen",
            "Full screen keyboard shortcut f",
            "Go to full screen",
            "Toggle fullscreen",
            "Full-screen mode",
            "View fullscreen",
        ):
            self.assertEqual(self.fills([*YT_WATCH, dict(self.FULL, title=name)], grow=[name])[0], [name])
        for name in ("Exit full screen (f)", "How to make a game full screen", "Full screen notifications"):
            self.assertEqual(self.fills([*YT_WATCH, dict(self.FULL, title=name)]), ([], None), name)

    def test_a_page_without_a_video(self):
        self.assertEqual(self.fills(YT_RESULTS), ([], None))

    def test_a_video_that_stays_small(self):
        self.assertEqual(
            self.fills([*YT_WATCH, self.FULL]),
            (["Full screen (f)"], (False, "I pressed the button for full screen, but the video stayed as it was.")),
        )

    def test_it_fills_the_screen_already(self):
        self.assertEqual(self.fills([*YT_WATCH, self.FULL], already=True), ([], (True, "It fills the screen already.")))

    def test_the_words(self):
        WA = window_actions

        def kinds(text):
            return [(one.kind, one.arg) for one in WA.parse(text) or []]

        for text in (
            "Full screen.",
            "Fullscreen, please.",
            "Make the video full screen.",
            "Make it full screen",
            "Go full screen",
            "Go to full screen",
            "Full screen mode",
            "Put the video in full screen",
            "Put this on full screen",
            "Show it in full screen",
            "Watch it in full screen",
            "Play it in full screen",
            "Open the video in full screen",
            "Make this movie full screen",
            "Enlarge the video",
            "Make the video bigger",
            "Make the player full screen",
            "Can you make the clip full screen?",
            "I want it in full screen",
        ):
            self.assertEqual(kinds(text), [("full", "on")], text)
        for text in (
            "Leave full screen.",
            "Exit full screen, please.",
            "Get out of full screen",
            "Close full screen",
            "Stop full screen",
            "End the full screen",
            "Full screen off",
            "Turn off full screen",
            "Exit fullscreen mode",
            "Go out of full screen",
            "Come out of the full screen",
            "Make the video small again",
            "Make the video smaller",
            "Quit full screen mode",
        ):
            self.assertEqual(kinds(text), [("full", "off")], text)
        for text in (
            "Maximize this window",
            "Make this window full screen",
            "Make Notepad full screen",
            "Make Edge bigger",
            "Enlarge the window",
        ):
            self.assertEqual([kind for kind, _ in kinds(text)], ["maximize"], text)
        for text in (
            "Make the text bigger",
            "Make the letters bigger",
            "Make the page bigger",
            "Enlarge the picture",
            "Search for full screen apps",
            "How do I leave full screen?",
        ):
            self.assertNotIn(kinds(text)[:1], ([("full", "on")], [("full", "off")], [("maximize", "")]), text)
        self.assertEqual(kinds("Play the next video in full screen"), [], "that is more than the size of it")


if __name__ == "__main__":
    unittest.main()
