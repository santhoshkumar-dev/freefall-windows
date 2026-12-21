"""Click / type into the Freefall Desk window at panel-relative positions (UI test helper).

Usage: python -I -B tools/ui_poke.py click X Y | type "text" | key ctrl+enter | where
Coordinates are relative to the Desk window's top-left in physical pixels.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ffdrive import winutil as wu  # noqa: E402


def desk():
    for w in wu.top_windows():
        if w.title == "Freefall" and w.cls.startswith("Qt"):
            return w
    return None


def main(argv):
    w = desk()
    if not w:
        print("Freefall window not visible")
        return 1
    if argv[0] == "where":
        print(w.rect)
        return 0
    wu.focus(w.hwnd, 2.0)
    if argv[0] == "click":
        x, y = w.rect[0] + int(argv[1]), w.rect[1] + int(argv[2])
        wu.glide(x, y)
        for up in (False, True):
            i = wu._INPUT(); i.type = 0
            i.mi = wu._MI(0, 0, 0, 0x0004 if up else 0x0002, 0, 0)
            wu._send([i])
            time.sleep(0.03)
    elif argv[0] == "type":
        for ch in argv[1]:
            for up in (False, True):
                i = wu._INPUT(); i.type = 1
                i.ki = wu._KI(0, ord(ch), 0x0004 | (2 if up else 0), 0, 0)
                wu._send([i])
            time.sleep(0.01)
    elif argv[0] == "key":
        names = {"ctrl": 0x11, "enter": 0x0D, "down": 0x28, "up": 0x26, "space": 0x20, "tab": 0x09, "esc": 0x1B}
        keys = [names[k] for k in argv[1].split("+")]
        for vk in keys:
            i = wu._INPUT(); i.type = 1; i.ki = wu._KI(vk, 0, 0, 0, 0); wu._send([i])
        for vk in reversed(keys):
            i = wu._INPUT(); i.type = 1; i.ki = wu._KI(vk, 0, 2, 0, 0); wu._send([i])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
