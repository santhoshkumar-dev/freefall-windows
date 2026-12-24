"""The temporary Foundry checkbox: ticks everything into place and puts the old provider back. No window, no network."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import runpy
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
ui = runpy.run_path(str(ROOT / "FreefallDesk.pyw"))
from PySide6.QtWidgets import QApplication, QCheckBox, QSystemTrayIcon, QVBoxLayout, QWidget
from ffdesk import cloud_settings
from ffdrive import foundry

app = QApplication([])
desk = ui["Desk"](ui["Theme"](False), QSystemTrayIcon(), True)
desk.save = lambda: None
desk.preview = False
desk.s.update(cloud_mode="Cloud", cloud_provider="gemini", cloud_models={"gemini": "gemini-helium"}, cloud_endpoints={})
with tempfile.TemporaryDirectory() as folder:
    env = Path(folder) / "a.env"
    env.write_text("AZURE_TENANT_ID=11111111-2222-3333-4444-555555555555\nAZURE_CLIENT_ID=a\nAZURE_CLIENT_SECRET=hush\n"
                   "AZURE_OPENAI_ENDPOINT=https://unit-test.openai.azure.com/\nAZURE_OPENAI_DEPLOYMENT_LUNA=luna-x\n", "utf-8")
    with patch.object(foundry, "env_path", return_value=env):
        page = QWidget()
        cloud_settings.controls(desk, QVBoxLayout(page))
        box = next(b for b in page.findChildren(QCheckBox) if "Foundry" in b.text())
        assert not box.isChecked()
        box.setChecked(True)
        assert (desk.s["cloud_provider"], desk.s["cloud_models"]["foundry"]) == ("foundry", "luna-x"), desk.s
        assert desk.s["cloud_endpoints"]["foundry"] == "https://unit-test.openai.azure.com/openai/v1"
        assert "hush" not in str(desk.s)
        if len(sys.argv) > 1:
            page.resize(620, 420)
            page.setStyleSheet(ui["stylesheet"](ui["Theme"](False)))
            page.grab().save(sys.argv[1])
        box.setChecked(False)
        assert (desk.s["cloud_provider"], desk.s["cloud_models"]["gemini"]) == ("gemini", "gemini-helium")
        desk.s["cloud_models"]["foundry"] = "terra-x"            # chosen by the person: ticking the box again keeps it
        box.setChecked(True)
        assert desk.s["cloud_models"]["foundry"] == "terra-x", desk.s["cloud_models"]
        box.setChecked(False)
        env.write_text("AZURE_CLIENT_ID=a\n", "utf-8")
        box.setChecked(True)
        assert not box.isChecked() and desk.s["cloud_provider"] == "gemini"
print("PASS · Foundry checkbox on, off and with a broken file")
sys.stdout.flush()
os._exit(0)
