"""Choose who thinks for Freefall: the paid plan, an own key, or a model on this PC. The welcome and the settings both show this.

Keys go into the Windows Credential Manager and nowhere else. Nothing gets a task before the user has agreed to what leaves the PC.
"""

import json
import re
import threading

from PySide6.QtCore import QProcess, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication, QButtonGroup, QFileDialog, QLineEdit, QWidget

from ffdrive.cloud import (
    PROVIDERS,
    RECOMMENDED,
    CloudError,
    credential,
    endpoint,
    key_in_file,
    read_catalog,
    valid_model,
    write_catalog,
)
from ffdrive.mind import bare
from . import plans
from .account import spell
from .kit import Button, Choice, Drop, Group, Line, Row, beside, column, empty, words

NEW = "+"  # the line of the list that adds a provider
CARDS = dict(
    paid=(
        "Freefall plan",
        "Nothing to set up: an account with credits. No key, and no bill from anybody else.",
        "Paid",
    ),
    key=(
        "My own API key",
        "OpenAI, Anthropic, Google and many more, or a provider of your own. You pay them for what you use.",
        "",
    ),
    local=("A model on this PC", "Free, and nothing leaves your PC. It needs a strong graphics card.", ""),
)


def only_key(text):
    """The key in what was pasted: that may be a whole line of an .env file, such as NAME_API_KEY="…"."""
    text = text.strip()
    line = re.fullmatch(r"""(?:export\s+)?[A-Z][A-Z0-9_]*(?:KEY|TOKEN|API)\s*[=:]\s*(["']?)(\S+)\1""", text)
    return line[2] if line else text


class Job(QProcess):
    """One question to a provider in a process of its own: which models there are, or whether this one sees. `then(result)`, unless it was given up."""

    def __init__(self, parent, job, then):
        super().__init__(parent)
        from .runtime import BRAIN_PY, ROOT

        self.then = then
        self.started.connect(lambda: (self.write((json.dumps(job) + "\n").encode()), self.closeWriteChannel()))
        self.finished.connect(self.over)
        self.errorOccurred.connect(lambda why: self.over() if why == QProcess.FailedToStart else None)
        self.setWorkingDirectory(str(ROOT))
        self.start(str(BRAIN_PY), ["-I", "-B", str(ROOT / "ffdrive/cloud_worker.py")])
        QTimer.singleShot(240000 if job["provider"] == "local" else 60000, self, self.kill)

    def over(self, *_):
        then, self.then = self.then, None
        if then:
            try:
                result = json.loads(bytes(self.readAllStandardOutput()))
            except ValueError:
                result = {"error": "That took too long, or was stopped."}
            then(result)
        self.deleteLater()

    def drop(self):
        self.then = None
        self.kill()


class Brain(QWidget):
    """`button`: with its own “Use this”. The welcome goes on with its own button instead."""

    changed = Signal()
    found = Signal(object)

    def __init__(self, desk, button=True):
        super().__init__()
        self.d, self.s, self.theme, self.button = desk, desk.s, desk.theme, button
        self.plan = plans.chosen(self.s)
        self.code = (
            self.s.get("cloud_provider")
            if self.s.get("cloud_provider") not in (None, "local", "custom") and self.plan == "key"
            else plans.FIRST[0]
        )
        self.job, self.homes, self.adding, self.elsewhere = None, None, False, False
        self.key = self.models = self.told = self.use = self.shows = None
        self.group = QButtonGroup(self)
        box = column(self, 10)
        for n, plan in enumerate(plans.offered()):
            title, detail, note = CARDS[plan]
            note = "In use" if button and self.active() and plan == self.plan else note
            card = Choice(self.theme, title, detail, note, plan == self.plan)
            self.group.addButton(card, n)
            box.addWidget(card)
        self.group.idClicked.connect(lambda n: self.pick(plans.offered()[n]))
        self.inside = QWidget()
        self.rows = column(self.inside, 10, (0, 4, 0, 0))
        box.addWidget(self.inside)
        self.found.connect(self.met)
        self.d.account.changed.connect(self.account_changed)
        self.fill()

    # ---- what is shown
    def pick(self, plan):
        self.plan, self.adding = plan, False
        self.fill()

    @property
    def target(self):
        return {"paid": plans.BEHIND, "local": "local"}.get(self.plan, self.code)

    def missing(self):
        return plans.why_not(self.s, self.plan, self.code)

    def active(self):
        s = self.s
        return (
            s.get("cloud_mode") == "Cloud"
            and s.get("cloud_provider") == self.target
            and self.d.allowed()
            and plans.chosen(s) == self.plan
        )

    def fill(self):
        """Everything below the cards, anew."""
        self.give_up()
        empty(self.rows)
        self.key = self.models = self.told = self.use = None
        getattr(self, "fill_" + self.plan)()
        self.goes = words("", "small")
        self.rows.addWidget(self.goes)
        if self.button:
            self.use = Button(self.theme, "Use this", self.take, "main")
            self.rows.addWidget(beside(self.use, None))
        self.show_state()

    def show_state(self):
        """What goes where, and whether it is ready."""
        self.goes.setText(plans.what_goes(self.s, self.target) if not (self.plan == "key" and self.adding) else "")
        if self.use:
            self.use.setVisible(not self.active() and not self.adding)
            self.use.setEnabled(not self.missing() and not self.job)
        self.changed.emit()

    def tell(self, text, bad=False):
        if self.told:
            self.told.setProperty("role", "bad" if bad else "small")
            self.told.style().unpolish(self.told)
            self.told.style().polish(self.told)
            self.told.setText(text)
            self.told.setVisible(bool(text))

    def fill_paid(self):
        account, missing = self.d.account, self.missing()
        self.shows = account.state()
        if not missing:
            row = Row(
                "Connected",
                account.words() if account.paid else f"{account.known.get('name') or 'Your account'}: {account.have()}",
            )
        elif account.code:
            row = Row(
                "Waiting for your browser",
                f"Sign in there, and check that it shows the code {spell(account.code)}.",
                Button(self.theme, "Open the page again", account.open),
            )
        elif plans.there():
            row = Row(
                "Your account",
                "Your browser opens a page on which you sign in. New accounts begin with free credits.",
                Button(self.theme, "Connect my account", account.connect_pc),
            )
        else:
            row = Row("Not open yet", missing)
        self.rows.addWidget(Group(self.theme, row))

    def account_changed(self):
        """It was connected in the browser, or there are more credits."""
        if self.plan == "paid" and self.shows != self.d.account.state():
            QTimer.singleShot(0, self, self.fill)  # not from inside of the button that goes away with it

    def fill_key(self):
        s, own = self.s, self.code in (self.s.get("custom_providers") or {})
        self.who = Drop(self.theme, "Provider")
        for code, name in plans.providers(s):
            self.who.addItem(name, code)
        self.who.insertSeparator(self.who.count())
        self.who.addItem("Add a provider of your own…", NEW)
        self.who.setCurrentIndex(self.who.findData(NEW if self.adding else self.code))
        self.who.activated.connect(self.choose)
        rows = [Row("Provider", "", (self.who, 1), below=True)]
        if self.adding:
            self.name, self.where = (
                Line("Name", name="Name of the provider"),
                Line("https://…/v1", name="Address of the provider"),
            )
            self.where.returnPressed.connect(self.add)
            rows.append(
                Row(
                    "Your provider",
                    "It has to understand the API of OpenAI: most of them do. A server on this PC may begin with http://localhost.",
                    (self.name, 2),
                    (self.where, 3),
                    Button(self.theme, "Add", self.add),
                    below=True,
                )
            )
            self.rows.addWidget(Group(self.theme, *rows))
            self.told = words("", "small")
            self.told.hide()
            self.rows.addWidget(self.told)
            return
        if own:
            rows[0].layout().addWidget(
                beside(
                    words((s.get("cloud_endpoints") or {}).get(self.code, ""), "small", False),
                    None,
                    Button(self.theme, "Remove this provider", self.remove, "quiet"),
                )
            )
        elif self.code == plans.FOUNDRY:
            rows.append(
                Row(
                    "Settings file",
                    "The .env file of your Foundry project. Requests are billed to that Azure account.",
                    Button(self.theme, "Choose the file…", self.choose_file),
                )
            )
        elif not PROVIDERS[self.code].base:
            self.where = Line("https://…", (s.get("cloud_endpoints") or {}).get(self.code, ""), "Address")
            self.where.editingFinished.connect(self.move)
            rows.append(Row("Address", "The address of your own resource there.", (self.where, 1), below=True))
        if self.code != plans.FOUNDRY:
            saved = self.has_key()
            self.key = Line(
                "Saved in Windows. Paste another one to replace it"
                if saved
                else "Found in .env.local. Paste another one to use that instead"
                if key_in_file(self.code)
                else "Paste your key",
                name="API key",
            )
            self.key.setEchoMode(QLineEdit.Password)
            self.key.setMaxLength(2048)
            self.key.setContextMenuPolicy(Qt.NoContextMenu)
            self.key.returnPressed.connect(self.save_key)
            things = [(self.key, 1), Button(self.theme, "Save", self.save_key)] + (
                [Button(self.theme, "Remove key", self.remove_key, "quiet")] if saved else []
            )
            rows.append(
                Row(
                    "Key",
                    "It is kept in the Credential Manager of Windows."
                    + (" Leave it empty when your provider wants none." if own else ""),
                    *things,
                    below=True,
                )
            )
        rows.append(self.model_row(self.code))
        self.rows.addWidget(Group(self.theme, *rows))

    def fill_local(self):
        s = self.s
        if self.homes is None:
            self.rows.addWidget(Group(self.theme, Row("Looking for a model server on this PC…")))
            threading.Thread(target=self.search, daemon=True).start()
            return
        now = (s.get("cloud_endpoints") or {}).get("local", "")
        self.who = Drop(self.theme, "Model server")
        for name, base, _ in self.homes:
            self.who.addItem(
                f"{name}   ·   {base.partition('//')[2].partition('/')[0].replace('127.0.0.1', 'localhost')}", base
            )
        self.who.addItem("Another address…", NEW)
        at = self.who.findData(now)
        self.who.setCurrentIndex(
            at
            if at >= 0 and not self.elsewhere
            else self.who.count() - 1
            if now or self.elsewhere or not self.homes
            else 0
        )
        self.who.activated.connect(self.settle_in)
        rows = [
            Row(
                "Model server",
                ""
                if self.homes
                else "None is running on this PC. Install Ollama or LM Studio, load a model that sees pictures, such as qwen3-vl, give it 32,000 tokens of context, and look again.",
                (self.who, 1),
                Button(self.theme, "Look again", self.look_again),
                below=True,
            )
        ]
        if self.who.currentData() == NEW:
            self.where = Line("http://localhost:11434/v1", now, "Address of the model server")
            self.where.editingFinished.connect(lambda: self.settle(self.where.text()))
            rows.append(
                Row("Address", "On this PC, or on another one in your home network.", (self.where, 1), below=True)
            )
        elif not now:
            self.settle(self.who.currentData(), quiet=True)
        rows.append(self.model_row("local"))
        self.rows.addWidget(Group(self.theme, *rows))

    def model_row(self, code):
        self.models = Drop(self.theme, "Model", writes=True)
        self.models.lineEdit().setPlaceholderText("Name of the model")
        self.offer(self.known(code))
        self.models.activated.connect(lambda _: self.keep_model())
        self.models.lineEdit().editingFinished.connect(self.keep_model)
        way = plans.sight(self.s, code)
        self.told = words(
            {
                "pixels": "Tested: it sees pictures.",
                "norm1000": "Tested: it sees pictures.",
                "none": "Tested: it cannot see pictures.",
            }.get(way, ""),
            "small",
        )
        row = Row(
            "Model",
            "It should be able to see pictures.",
            (self.models, 1),
            Button(self.theme, "Refresh", self.refresh, detail="Get the list of models"),
            Button(self.theme, "Test it", lambda: self.check(None, True)),
            below=True,
        )
        row.layout().addWidget(self.told)
        self.told.setVisible(bool(way))
        return row

    def known(self, code):
        """The models that are known already, without asking anybody."""
        if code == "local":
            return next(
                (
                    models
                    for _, base, models in self.homes or ()
                    if base == (self.s.get("cloud_endpoints") or {}).get("local")
                ),
                [],
            )
        try:
            return [one["id"] for one in read_catalog(code, plans.address(self.s, code))]
        except CloudError:
            return []

    def offer(self, ids):
        now, best = plans.model(self.s, self.target), RECOMMENDED.get(self.target)
        ids = sorted(ids, key=lambda one: (one != now, one != best, one))
        self.models.blockSignals(True)
        self.models.clear()
        self.models.addItems(ids or [one for one in (now or best,) if one])
        self.models.setEditText(now or (plans.likely(ids) if self.plan == "local" else ""))
        self.models.blockSignals(False)
        if not now and self.models.currentText():
            self.keep_model()

    # ---- what is changed
    def choose(self, _=0):
        code = self.who.currentData()
        self.adding = code == NEW
        if code and not self.adding:
            self.code = code
        self.fill()

    def add(self):
        try:
            self.code = plans.add(self.s, self.name.text(), self.where.text())
        except CloudError as problem:
            return self.tell(str(problem), True)
        self.adding = False
        self.d.save()
        self.fill()

    def remove(self):
        plans.drop(self.s, self.code)
        self.code = plans.FIRST[0]
        self.d.save()
        self.fill()

    def move(self):
        """Another address for a provider that gives everybody their own."""
        text = self.where.text().strip()
        if not text:
            return
        try:
            self.s["cloud_endpoints"] = {**self.s.get("cloud_endpoints", {}), self.target: endpoint(self.target, text)}
        except CloudError as problem:
            return self.tell(str(problem), True)
        self.d.save()
        self.tell("")
        self.show_state()

    def choose_file(self):
        from ffdrive import foundry

        name, _ = QFileDialog.getOpenFileName(
            self.window(), "The settings file of your Foundry project", "", "Settings (.env* *.env);;All files (*)"
        )
        if not name:
            return
        try:
            values = foundry.config(name)
            base = endpoint(plans.FOUNDRY, values["base"])
        except CloudError as problem:
            return self.tell(problem.detail, True)
        s = self.s
        s["foundry_env"] = name
        s["cloud_endpoints"] = {**s.get("cloud_endpoints", {}), plans.FOUNDRY: base}
        s["cloud_models"] = {
            **s.get("cloud_models", {}),
            plans.FOUNDRY: s.get("cloud_models", {}).get(plans.FOUNDRY) or values["model"],
        }
        self.d.save()
        self.fill()

    def has_key(self):
        try:
            return credential(self.code, plans.address(self.s, self.code), "saved") not in (None, "none")
        except (CloudError, OSError):
            return False

    def change_key(self, how):
        key = only_key(self.key.text())
        self.key.clear()
        try:
            credential(self.code, plans.address(self.s, self.code), how, key)
        except (CloudError, OSError) as problem:
            return self.tell(
                str(problem) if isinstance(problem, CloudError) else "Windows did not let me save that.", True
            )
        self.fill()
        if how == "save":
            self.refresh()

    def save_key(self):
        if self.key.text().strip():
            self.change_key("save")

    def remove_key(self):
        self.change_key("remove")

    def keep_model(self):
        name = self.models.currentText().strip()
        if name and not valid_model(name):
            return self.tell("That is no name of a model.", True)
        if name != (self.s.get("cloud_models") or {}).get(self.target):
            self.s["cloud_models"] = {**self.s.get("cloud_models", {}), self.target: name}
            self.d.save()
            self.tell("")
            QTimer.singleShot(0, self, self.show_state)

    # ---- the model server on this PC
    def search(self):
        found = plans.servers()
        try:
            self.found.emit(found)
        except RuntimeError:
            pass  # the window was closed meanwhile

    def met(self, homes):
        self.homes = homes
        if self.plan == "local":
            self.fill()

    def look_again(self):
        self.homes = None
        self.fill()

    def settle_in(self, _=0):
        base = self.who.currentData()
        self.elsewhere = base == NEW
        if self.elsewhere:
            return self.fill()
        self.settle(base)

    def settle(self, base, quiet=False):
        text = (base or "").strip()
        if not text or text == (self.s.get("cloud_endpoints") or {}).get("local"):
            return
        try:
            base = endpoint("local", text)
        except CloudError as problem:
            return self.tell(str(problem), True)
        self.s["cloud_endpoints"] = {**self.s.get("cloud_endpoints", {}), "local": base}
        self.s["cloud_models"] = {
            code: name for code, name in self.s.get("cloud_models", {}).items() if code != "local"
        }
        self.d.save()
        if not quiet:
            QTimer.singleShot(0, self, self.fill)

    # ---- asking the provider
    def give_up(self):
        job, self.job = self.job, None
        if job:
            job.drop()

    def ask(self, kind, then, **more):
        try:
            base = plans.address(self.s, self.target)
        except CloudError as problem:
            return self.tell(str(problem), True)
        self.give_up()

        def over(result):
            self.job = None
            then(result)
            self.show_state()

        self.job = Job(self, dict(kind=kind, provider=self.target, endpoint=base, **more), over)
        self.show_state()

    def refresh(self):
        """Which models there are."""
        if not PROVIDERS[self.target].discovery:
            return self.tell("This provider has no list. Write the name of the model as it stands on their website.")
        if not plans.keyed(self.s, self.target):
            return self.tell(f"{plans.named(self.s, self.target)} still needs your key.", True)
        self.tell("Getting the list…")

        def then(result):
            if "error" in result:
                return self.tell(result["error"], True)
            rows = result["models"]
            try:
                write_catalog(self.target, plans.address(self.s, self.target), rows)
            except (CloudError, OSError):
                pass
            self.offer([one["id"] for one in rows])
            self.tell(f"{len(rows)} models. Choose one that sees pictures.")

        self.ask("models", then)

    def check(self, then=None, anew=False):
        """Whether it answers and sees, before it gets a task. `then(works)`"""
        code = self.target
        if self.missing():
            self.tell(self.missing(), True)
            return then and then(False)
        if not anew and (code in (plans.BEHIND, plans.FOUNDRY, "openai") or plans.sight(self.s, code)):
            return then and then(True)
        self.tell(
            "Testing it with a small picture…"
            + (" The first time a model at home has to be loaded, that can take a minute." if code == "local" else "")
        )

        def over(result):
            if "error" in result:
                self.tell(result["error"], True)
            else:
                plans.seen(self.s, code, result["sight"])
                self.d.record_cloud_usage(result.get("usage", {}))
                self.d.save()
                took = f"{result['ms'] / 1000:.1f} s"
                self.tell(
                    f"It works. An answer took {took}, and it sees pictures."
                    if result["sight"] != "none"
                    else f"It answers in {took}, but it cannot see pictures. Freefall then goes by the names of buttons and texts only: games, maps and photos will not work."
                )
            if then:
                then("error" not in result)

        self.ask("sight", over, model=plans.model(self.s, code))

    def take(self):
        """“Use this”: the words above the button say what that means."""

        def go(works):
            if works:
                plans.use(self.d, self.plan, self.code)
                for n, plan in enumerate(plans.offered()):
                    card = self.group.button(n)
                    card.note = "In use" if plan == self.plan else CARDS[plan][2]
                    card.updateGeometry()
                    card.update()
                self.show_state()
                self.tell("From now on Freefall uses this.")

        self.check(go)

    # ---- by voice
    def said(self, key):
        """“OpenAI”, “use Groq”, “paste”, “the model qwen”. True when it was for this page."""
        if (
            self.plan == "key"
            and re.fullmatch(r"paste(?: (?:it|this|that|(?:the|my) key))?(?: here)?", key)
            and self.key
        ):
            self.key.setText(QApplication.clipboard().text().strip())
            self.save_key()
            return True
        order = re.sub(
            r"^(?:(?:please|use|take|choose|select|pick|i (?:want|have|use)|switch to|change to|the|provider|my|key|from) )+",
            "",
            key,
        )
        if self.plan == "key" and not self.adding and 0 < len(order.split()) < 5:
            hits = [
                code
                for code, name in plans.providers(self.s)
                if order in (bare(name), bare(name).split()[0])
                or order.split()[0] == bare(name).split()[0]
                and len(order) > 3
            ]
            if len(hits) == 1:
                self.code = hits[0]
                self.fill()
                return True
        if self.models and (m := re.fullmatch(r"(?:use )?(?:the )?model (.{2,40})", key)):
            flat = re.sub(r"\W", "", m[1])
            hit = next(
                (
                    self.models.itemText(n)
                    for n in range(self.models.count())
                    if flat in re.sub(r"\W", "", self.models.itemText(n).lower())
                ),
                "",
            )
            if hit:
                self.models.setEditText(hit)
                self.keep_model()
                return True
        return False
