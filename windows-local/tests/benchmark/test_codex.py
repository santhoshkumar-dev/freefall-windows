"""Codex as the agent: what of the conversation reaches the model, and the way from a question to lines and back. The app server is pretended."""

import json
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import codex
from ffdrive import listed
from ffdrive.cloud import CloudError


def said(*texts):
    return dict(type="message", role="user", content=[dict(type="input_text", text=text) for text in texts])


def call(lines):
    return dict(type="function_call", name="pc", arguments=json.dumps(dict(lines=lines)))


def result(*texts):
    return dict(
        type="function_call_output",
        output=[dict(type="input_text", text=text) for text in texts] if len(texts) > 1 else texts[0],
    )


class Conversation(unittest.TestCase):
    def test_only_the_newest_screen_is_left(self):
        talk = codex.conversation(
            [
                dict(type="message", role="developer", content=[dict(type="input_text", text="the guide")]),
                said("play a song", codex.AROUND + "Time: now", codex.SCREEN + "old list"),
                call("click Play #1"),
                result("Your lines did this: x", codex.SCREEN + "new list"),
            ]
        )
        self.assertEqual(
            talk,
            [
                ("user", "play a song"),
                ("assistant", "click Play #1"),
                ("user", "Your lines did this: x\n" + codex.AROUND + "Time: now\n" + codex.SCREEN + "new list"),
            ],
        )

    def test_what_was_said_before_never_changes(self):
        """Only then it is stored once and read again. When it changes, all of it is paid for once more with every question."""
        items, before = (
            [dict(type="message", role="developer", content=[dict(type="input_text", text="the guide")])],
            [],
        )
        for n, one in enumerate(
            (
                said("play a song", codex.AROUND + "Time: 1", codex.SCREEN + "a"),
                call("click Play #1"),
                result("Your lines did this: x", codex.SCREEN + "b"),
                call("done: It plays."),
                result("The user has read your answer."),
                dict(type="message", role="assistant", content=[dict(type="output_text", text="It plays.")]),
                said("louder", codex.AROUND + "Time: 2", codex.SCREEN + "c"),
                call("volume up"),
                result("Your lines did this: y", codex.SCREEN + "d"),
            )
        ):
            items.append(one)
            if one["type"] == "function_call_output" and len(one["output"]) == 2 or one.get("role") == "user":
                talk = codex.conversation(items)
                self.assertEqual(talk[: len(before)], before)
                self.assertEqual(sum(text.count(codex.SCREEN) + text.count(codex.AROUND) for _, text in talk[:-1]), 0)
                before = talk[:-1]
        self.assertIn("Time: 2", talk[-1][1])
        self.assertNotIn("Time: 1", str(talk))

    def test_the_end_of_a_task_and_the_next_one(self):
        talk = codex.conversation(
            [
                said("one", codex.SCREEN + "a"),
                call("done: One."),
                result("The user has read your answer."),
                dict(type="message", role="assistant", content=[dict(type="output_text", text="One.")]),
                said("two", codex.SCREEN + "b"),
            ]
        )
        self.assertEqual(
            talk,
            [
                ("user", "one"),
                ("assistant", "done: One."),
                ("user", "The user has read your answer.\ntwo\n" + codex.SCREEN + "b"),
            ],
        )

    def test_a_turn_that_was_broken_off(self):
        talk = codex.conversation(
            [
                said("one", codex.SCREEN + "a"),
                said("<turn_aborted>\nlong words of Codex"),
                said("the other one", codex.SCREEN + "b"),
            ]
        )
        self.assertEqual(len(talk), 1)
        self.assertNotIn("long words", talk[0][1])

    def test_the_guide_for_a_conversation(self):
        self.assertIn("After each of your answers you get back what your lines did", listed.TALK)
        self.assertNotIn("Done so far", listed.TALK)


class Pretend:
    """The app server: it asks the model through `think`, and hands over its call."""

    gone = False

    def __init__(self, agent):
        self.agent, self.items, self.calls, self.sent = agent, [], [], []

    def call(self, method, timeout=0, **params):
        self.calls.append(method)
        if method == "turn/start":
            self.agent.heard(dict(method="turn/started", params=dict(threadId="t", turn=dict(id="u"))))
            self.items.append(said(*[one["text"] for one in params["input"] if one["type"] == "text"]))
            threading.Thread(target=self.think).start()
        if method == "turn/interrupt":
            self.agent.heard(
                dict(method="turn/completed", params=dict(threadId="t", turn=dict(id="u", status="interrupted")))
            )
        return dict(turn=dict(id="u"))

    def send(self, **message):
        self.sent.append(message)
        if "result" in message:
            self.items.append(
                result(*[one["text"] for one in message["result"]["contentItems"] if one["type"] == "inputText"])
            )
            threading.Thread(target=self.think).start()

    def think(self):
        try:
            items, _ = self.agent.think(dict(input=self.items))
        except CloudError:
            return self.agent.heard(
                dict(method="turn/completed", params=dict(threadId="t", turn=dict(id="u", status="failed")))
            )
        self.items += items
        if items[0]["type"] == "function_call":
            return self.agent.heard(
                dict(
                    id=len(self.items),
                    method="item/tool/call",
                    params=dict(threadId="t", turnId="u", tool="pc", arguments=json.loads(items[0]["arguments"])),
                )
            )
        self.agent.heard(
            dict(method="turn/completed", params=dict(threadId="t", turn=dict(id="u", status="completed")))
        )


class Asking(unittest.TestCase):
    def setUp(self):
        self.asked, self.answers = [], []

        def ask(guide, text, use, jpeg, effort, hands, part, history):
            self.asked.append((text, list(history)))
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer, dict(input=10, output=2)

        self.agent = codex.Agent(
            NS(s=dict(cloud_provider="foundry"), log=lambda text: None),
            NS(ask=ask, warm=lambda use: None, settings=lambda: ("foundry", "m", "")),
        )
        self.agent.server, self.agent.thread, self.agent.wear = (
            Pretend(self.agent),
            "t",
            ("foundry", "m", self.agent.guide()),
        )
        self.agent.used = codex.time.monotonic()

    def question(self, **parts):
        return dict(
            text="whole question",
            effort="none",
            parts=dict(dict(first=False, said="", words=[], context="", did="", screen="list"), **parts),
        )

    def test_a_task_of_two_answers_and_its_end(self):
        self.answers = ["click Play #1", "done: It plays."]
        self.assertEqual(
            self.agent.ask(self.question(first=True, said='The user says: "play"', context="Time: now")),
            ("click Play #1", dict(input=10, output=2)),
        )
        self.assertEqual(self.agent.ask(self.question(did="- it plays", screen="new list"))[0], "done: It plays.")
        self.assertEqual(self.agent.server.calls, ["turn/start"], "one turn for one task")
        text, history = self.asked[1]
        self.assertEqual(history[0][0], "user")
        self.assertNotIn(codex.SCREEN + "list", history[0][1])
        self.assertIn(codex.SCREEN + "new list", text)
        self.agent.over(dict(status="done", summary="It plays.", last=["checked"]))
        with self.agent.cv:
            self.assertTrue(self.agent.cv.wait_for(lambda: not self.agent.turn, 3))
        self.assertEqual(len(self.asked), 2, "the model is not asked for the last words")

    def test_the_user_speaks_while_it_works(self):
        self.answers = ["click Red #1", "click Blue #2"]
        self.agent.ask(self.question(first=True, said='The user says: "red"'))
        self.agent.ask(self.question(words=["no, the blue one"]))
        self.assertEqual(self.agent.server.calls, ["turn/start", "turn/steer"])
        self.assertIn("not carried out", self.asked[1][0])

    def test_an_error_of_the_provider_is_told_as_it_is(self):
        self.answers = [CloudError("Provider rate limit reached.", "rate_limit", 429)]
        with self.assertRaises(CloudError) as problem:
            self.agent.ask(self.question(first=True, said="x"))
        self.assertEqual(problem.exception.code, "rate_limit")

    def test_without_codex_the_own_loop_works(self):
        self.agent.server.call = lambda *a, **k: (_ for _ in ()).throw(codex.Lost("gone"))
        self.agent.server.close = lambda: None
        with self.assertRaises(codex.Lost):
            self.agent.ask(self.question(first=True, said="x"))
        self.assertFalse(self.agent.able(), "it is left alone for a while")


class Line(unittest.TestCase):
    """A new line to the model takes more than a second. Nobody waits for that while one is there."""

    def test_a_line_that_is_being_checked_is_no_busy_one(self):
        from ffdesk import plan
        from ffdrive.openline import OpenLine

        class Wire:
            def alive(self):
                return True

            def close(self):
                pass

            def answers(self):  # the other side answers after a moment
                time.sleep(0.2)
                return True

        dialled = []

        def dial(*_):
            dialled.append(1)
            time.sleep(0.1)
            return Wire()

        desk = NS(
            s=dict(cloud_provider="foundry", cloud_models=dict(foundry="m"), cloud_endpoints={}), plan=NS(eyes=True)
        )
        model = plan.Model(desk)
        line = OpenLine(None, 5, dial)
        model.lines["act"].append(line)
        both = [
            threading.Thread(target=line.open, args=("https://here/v1", {"Authorization": "x"})) for _ in range(2)
        ]  # somebody begins to speak, and right after it the task begins
        both[0].start()
        time.sleep(0.05)
        both[1].start()
        time.sleep(0.12)  # the first one is done, the second one still asks whether the line is alive
        self.assertTrue(line.lock.locked())
        self.assertIs(model.line("act"), line)
        for one in both:
            one.join()
        self.assertEqual((line.opening, len(dialled)), (0, 1))
        line.taken = True
        self.assertIsNot(model.line("act"), line)
        line.end.cancel()


if __name__ == "__main__":
    unittest.main()
