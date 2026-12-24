"""Cloud provider controls on the existing Models page."""
import json
from PySide6.QtCore import QProcess, QSignalBlocker, QTimer, Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QLineEdit, QListWidget
from .common import Sheet, Voiced, btn, label, row
from .runtime import BRAIN_PY, ROOT, VOICE_PROVIDERS
from ffdrive.cloud import (PROVIDERS, RECOMMENDED, CloudError, catalog_path, credential,
                           endpoint, read_catalog, valid_model, write_catalog)


class Chooser(Voiced, QFileDialog):
    """The window of Windows for a file. By voice it can only be closed."""
    def introduce(self):
        self.tell("A window to choose a file is open. Somebody has to choose the settings file for Foundry there. Say “close” to leave it.")

    def answer(self, text):
        from ffdrive.mind import bare, refused
        from .common import CLOSE, READ
        key = bare(text)
        if key in READ:
            self.introduce()
        elif key in CLOSE or refused(key):
            self.reject()
        else:
            return False
        return True


def controls(desk, layout, *, setup=False, on_mode=None):
    from .common import layout as stack
    from PySide6.QtWidgets import QWidget
    mode = QComboBox()
    mode.setAccessibleName("Run models")
    mode.addItems(["Local", "Cloud", "Hybrid"])
    mode.setCurrentText(desk.s.get("cloud_mode", "Local"))
    chooser = QComboBox()
    chooser.setAccessibleName("Provider")
    for code, spec in PROVIDERS.items():
        chooser.addItem(spec.name, code)
    chooser.setCurrentIndex(max(0, chooser.findData(desk.s.get("cloud_provider"))))
    address = QLineEdit()
    address.setPlaceholderText("HTTPS API base URL")
    address.setAccessibleName("HTTPS API base URL")
    model = QComboBox()
    model.setEditable(True)
    model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    model.setMinimumContentsLength(15)
    model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    model.setAccessibleName("Model ID")
    model.lineEdit().setPlaceholderText("Model ID")
    secret = QLineEdit()
    secret.setEchoMode(QLineEdit.EchoMode.Password)
    secret.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
    secret.setMaxLength(2048)
    secret.setPlaceholderText("New API key")
    secret.setAccessibleName("API key")
    status = label("", "muted", True)
    metadata = label("", "muted", True)
    voice = label("Voice · Gemini Live 1 · Uses the same Gemini key", "muted", True)
    process = QProcess(chooser)
    timer = QTimer(process, singleShot=True, interval=40000)
    models = {}
    probing = False

    def report(text):
        """How it ended: shown, and spoken to whoever works by voice."""
        status.setText(text)
        if desk.listener.wanted and status.isVisible():
            desk.say(text)

    def save(name, value):
        if not desk.preview:
            desk.s[name] = value
            desk.save()

    def show_metadata():
        item = models.get(model.currentText())
        recommended = model.currentText() == RECOMMENDED.get(chooser.currentData())
        if not item:
            metadata.setText("Recommended model · Refresh to check account access." if recommended
                             else "Model capability, context and price unverified.")
            return
        vision = {None: "unknown", True: "reported", False: "unavailable"}[item.get("vision")]
        prices = item.get("pricing") or {}
        price = "unknown"
        try:
            if "prompt" in prices and "completion" in prices:
                price = f"${float(prices['prompt']) * 1e6:g} input / ${float(prices['completion']) * 1e6:g} output per 1M tokens"
        except (TypeError, ValueError):
            pass
        prefix = "Recommended · " if recommended else ""
        if chooser.currentData()=="gemini" and model.currentText()=="gemini-helium":
            metadata.setText("Recommended for Drive   ·   Text, images and video   ·   1M context")
        else:
            metadata.setText(f"{prefix}Context {item.get('context') or 'unknown'} · Vision {vision} · Price {price}")

    def store_model():
        value = model.currentText().strip()
        if not value or valid_model(value):
            choices = dict(desk.s.get("cloud_models", {}))
            choices[chooser.currentData()] = value
            save("cloud_models", choices)
            desk.controls()
        else:
            status.setText("Invalid model ID.")
        show_metadata()

    def populate(items, selected):
        models.clear()
        models.update((item["id"], item) for item in items)
        ids = sorted(models)
        recommended = RECOMMENDED.get(chooser.currentData())
        if recommended in ids:
            ids.remove(recommended)
            ids.insert(0, recommended)
        with QSignalBlocker(model):
            model.clear()
            model.addItems(ids)
            model.setEditText(selected)
        browse.setText(f"Choose a model ({len(ids)})" if ids else "Choose a model")
        browse.setEnabled(bool(ids) and not desk.preview)
        show_metadata()

    def choose_model():
        picker = Sheet(desk, "Choose a cloud model", 450, 430)
        search = QLineEdit()
        search.setPlaceholderText("Search model IDs")
        search.setAccessibleName("Search model IDs")
        matches = QListWidget()
        matches.setAccessibleName("Models")
        picker.lay.addWidget(search)
        picker.lay.addWidget(matches, 1)
        recommended = RECOMMENDED.get(chooser.currentData())
        ids = sorted(models, key=lambda name: (name != recommended, name))

        def filter_models():
            query = search.text().strip().casefold()
            matches.clear()
            matches.addItems([name for name in ids if query in name.casefold()])
            matches.setCurrentRow(next((i for i in range(matches.count())
                                        if matches.item(i).text() == model.currentText()), 0))

        def accept():
            item = matches.currentItem()
            if item:
                model.setEditText(item.text())
                store_model()
                picker.accept()

        search.textChanged.connect(filter_models)
        search.returnPressed.connect(accept)
        matches.itemDoubleClicked.connect(lambda _: accept())
        row(picker.lay, None, btn("Use selected model", accept, "run"))
        filter_models()
        search.setFocus()
        picker.exec()

    def provider_changed():
        code = chooser.currentData()
        save("cloud_provider", code)
        if desk.listener.engine == "local":
            desk.listener.provider = code       # the ear on this PC stays the same
        desk.share.setChecked(False)
        address.setVisible(not PROVIDERS[code].base)
        address.setText(desk.s.get("cloud_endpoints", {}).get(code, ""))
        secret.clear()
        chosen = desk.s.get("cloud_models", {}).get(code, "") or RECOMMENDED.get(code, "")
        try:
            cached = read_catalog(code, base_url())
        except CloudError:
            cached = []
        populate(cached, chosen)
        if chosen and not desk.s.get("cloud_models", {}).get(code):
            store_model()
        voice.setText("Voice does not work with this provider. Without hands, use Google Gemini, OpenAI or Microsoft Foundry." if code not in VOICE_PROVIDERS else "Voice · understood on this PC" if desk.s.get("local_voice", True) else "Voice · Azure Whisper, up to 3 phrases a minute" if code == "foundry" else
                      "Voice · Gemini Live 1 with your saved Gemini key" if code == "openai" else "Voice · Gemini Live 1 · Uses the same Gemini key")
        for widget in (secret, save_key, remove_key):
            widget.setVisible(code != "foundry")
        address.setReadOnly(code == "foundry")
        with QSignalBlocker(foundry):
            foundry.setChecked(code == "foundry")
        manual = not PROVIDERS[code].discovery
        connection.setEnabled(not manual)
        if cached:
            status.setText(f"{len(cached)} models from the last successful catalog refresh.")
        else:
            status.setText("Signs in with your project's .env file. Requests are billed to that Azure account."
                           if code == "foundry" else "Enter a model ID from the provider console."
                           if manual else "Save a key, then use Refresh model list.")
        key_hint()
        show_metadata()
        desk.controls()

    def use_foundry(on):
        """One switch for temporary testing: fills in everything, and puts the old provider back."""
        from ffdrive import foundry as source
        if not on:
            chooser.setCurrentIndex(max(0, chooser.findData(desk.s.get("foundry_previous", "gemini"))))
            return
        path = source.env_path()
        if not path or not path.is_file():
            window = Chooser(desk, "Choose the .env file with the Foundry settings", "", "Settings (.env* *.env);;All files (*)")
            window.setFileMode(QFileDialog.FileMode.ExistingFile)
            name = window.selectedFiles()[0] if window.exec() and window.selectedFiles() else ""
            path = name
            if name:
                save("foundry_env", name)
        try:
            values = source.config(path)
            base = endpoint("foundry", values["base"])
        except CloudError as exc:
            with QSignalBlocker(foundry):
                foundry.setChecked(False)
            report(str(exc))
            status.setText(exc.detail)
            return
        if chooser.currentData() != "foundry":
            save("foundry_previous", chooser.currentData())
        save("cloud_endpoints", {**desk.s.get("cloud_endpoints", {}), "foundry": base})
        chosen = desk.s.get("cloud_models", {})
        save("cloud_models", {**chosen, "foundry": chosen.get("foundry") or values["model"]})
        if mode.currentText() != "Cloud":
            mode.setCurrentText("Cloud")
        chooser.setCurrentIndex(chooser.findData("foundry"))

    def key_hint():
        try:
            saved = not desk.preview and bool(credential(chooser.currentData(),base_url()))
        except (CloudError,OSError):
            saved = False
        secret.setPlaceholderText("Key saved in Windows · Paste to replace" if saved else "Paste API key")
        remove_key.setEnabled(saved)

    def base_url():
        return endpoint(chooser.currentData(), address.text())

    def persist_endpoint():
        base = base_url()
        code = chooser.currentData()
        if not PROVIDERS[code].base:
            save("cloud_endpoints", {**desk.s.get("cloud_endpoints", {}), code: base})
        return base

    def change_credential(operation):
        try:
            base = persist_endpoint()
            credential(chooser.currentData(), base, operation, secret.text().strip())
            catalog_path(chooser.currentData()).unlink(missing_ok=True)
            populate([], model.currentText())
            report("API key saved in Windows Credential Manager." if operation == "save" else "API key removed.")
        except (CloudError, OSError) as exc:
            report(str(exc) if isinstance(exc, CloudError) else "Credential Manager unavailable.")
        finally:
            secret.clear()
            key_hint()
            desk.controls()

    def busy(active):
        for widget in (mode, foundry, chooser, address, secret, model, save_key, remove_key, probe, browse):
            widget.setEnabled(not active)
        if not active:
            key_hint()
            browse.setEnabled(bool(models))
        connection.setEnabled(not active and PROVIDERS[chooser.currentData()].discovery)

    def refresh(test_generation=False):
        nonlocal probing
        try:
            base = persist_endpoint()
        except CloudError as exc:
            report(str(exc))
            return
        job = {"kind": "models", "provider": chooser.currentData(), "endpoint": base}
        if test_generation:
            chosen = model.currentText().strip()
            if not valid_model(chosen):
                report("Choose a model ID before testing generation.")
                return
            prompt = Sheet(desk, "Test cloud generation?", 420, 190)
            prompt.lay.addWidget(label(f"Send a synthetic prompt to {base} using {chosen}? This request may be billed.",
                                       wrap=True))
            row(prompt.lay, btn("Cancel", prompt.reject), None, btn("Send test once", prompt.accept, "run"))
            if not prompt.exec():
                return
            job.update(kind="answer", model=chosen, text="Reply with the single word Ready.")
        probing = test_generation
        process.setProgram(str(BRAIN_PY))
        process.setArguments(["-I", "-B", str(ROOT / "ffdrive/cloud_worker.py")])
        process.setWorkingDirectory(str(ROOT))
        payload = (json.dumps(job) + "\n").encode()
        process.setProperty("payload", payload)
        busy(True)
        status.setText("Testing model generation…" if probing else "Checking credentials and fetching models…")
        process.start()
        timer.start(60000 if probing else 40000)

    def started():
        process.write(process.property("payload"))
        process.closeWriteChannel()

    def finished():
        timer.stop()
        busy(False)
        try:
            result = json.loads(bytes(process.readAllStandardOutput()))
        except ValueError:
            result = {"error": "Model discovery timed out or stopped."}
        if "error" in result:
            report(result["error"] + (" Last successful model list is still available." if models else ""))
            return
        if probing:
            desk.record_cloud_usage(result.get("usage", {}))
            report("The selected model returned a complete response.")
            return
        previous = model.currentText()
        items = result["models"]
        code = chooser.currentData()
        recommended = RECOMMENDED.get(code)
        available = {item["id"] for item in items}
        selected = previous or (recommended if recommended in available else "")
        populate(items, selected)
        if selected and not previous:
            store_model()
        try:
            write_catalog(code, base_url(), items)
        except (CloudError, OSError):
            pass
        warning = " · Selected model absent from catalog" if previous and previous not in models else ""
        report(f"Connection checked · {len(models)} generation models listed{warning}")
        show_metadata()

    save_key = btn("Save key", lambda: change_credential("save"), "secondary")
    remove_key = btn("Remove key", lambda: change_credential("remove"), "secondary")
    connection = btn("Refresh model list", lambda: refresh(), "secondary")
    browse = btn("Choose a model", choose_model, "secondary")
    probe = btn("Test generation", lambda: refresh(True), "secondary")
    row(layout, label("Run models"), None, mode)
    local_hint = label("Choose Cloud to use Gemini. Local runs on this PC.", "muted", True)
    layout.addWidget(local_hint)
    local_hint.setVisible(mode.currentText()=="Local")
    details = QWidget()
    layout.addWidget(details)
    content = stack(details, gap=9)
    foundry = QCheckBox("Temporary testing: use Microsoft Foundry")
    foundry.toggled.connect(use_foundry)
    foundry.before = lambda on: ("Then your words and what is on the screen go to Microsoft Foundry.", "allow") if on else None
    content.addWidget(foundry)
    row(content,label("Provider"),(chooser,1))
    content.addWidget(address)
    row(content,(model,1),browse)
    content.addWidget(metadata)
    row(content,(secret,1),save_key,remove_key)
    row(content,connection,probe,None)
    content.addWidget(status)
    content.addWidget(voice)
    details.setVisible(mode.currentText()!="Local")
    fallback = QCheckBox("Try local View if a cloud answer fails")
    fallback.setChecked(desk.s.get("cloud_local_fallback", False))
    fallback.toggled.connect(lambda value: save("cloud_local_fallback", value))
    content.addWidget(fallback)
    fallback.setVisible(mode.currentText()=="Hybrid")
    usage = desk.s.get("cloud_usage", {})
    for period, meters in (() if setup else (("Session", desk.cloud_usage), ("Day", usage.get("daily", {})),
                           ("Month", usage.get("monthly", {})))):
        counts = " · ".join(f"{meters[key]:,} {key}" for key in ("input", "output", "cached", "reasoning", "requests") if key in meters)
        cost = f"${meters['reported_usd']:.6f} on requests reporting cost" if "reported_usd" in meters else "cost unknown"
        date = f" {meters['date']}" if "date" in meters else ""
        if not counts:
            continue
        content.addWidget(label(f"{period}{date} · {counts or 'no token counts reported'} · {cost}", "muted", True))
    provider_changed()
    def change_mode(value):
        save("cloud_mode", value)
        if value == "Cloud" and desk.host:
            desk.stop_services()
        fallback.setEnabled(value != "Cloud" and not desk.preview)
        local_hint.setVisible(value=="Local")
        details.setVisible(value!="Local")
        fallback.setVisible(value=="Hybrid")
        desk.share.setChecked(False)
        desk.drive_ok = False
        desk.mode_changed()
        if on_mode:
            on_mode()
    mode.currentTextChanged.connect(change_mode)
    chooser.currentIndexChanged.connect(provider_changed)
    model.activated.connect(lambda _: store_model())
    model.lineEdit().editingFinished.connect(store_model)
    model.currentTextChanged.connect(lambda _: show_metadata())
    process.started.connect(started)
    process.finished.connect(finished)
    process.errorOccurred.connect(lambda error: finished() if error == QProcess.ProcessError.FailedToStart else None)
    timer.timeout.connect(process.kill)
    fallback.setEnabled(mode.currentText() != "Cloud" and not desk.preview)
    if desk.preview:
        for widget in (mode, foundry, chooser, address, model, secret, save_key, remove_key, connection, probe, fallback):
            widget.setEnabled(False)

