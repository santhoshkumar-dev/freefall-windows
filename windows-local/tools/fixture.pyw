"""Input test fixture: a window that records every mouse and key event it receives (JSON lines).

Usage: pythonw tools/fixture.pyw <events.jsonl>
Writes {"ready": true, "canvas": [x, y, w, h], "entry": [x, y, w, h]} (physical px) first.
"""
import ctypes
import json
import sys
import time
import tkinter as tk

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
out = open(sys.argv[1], "w", buffering=1, encoding="utf8")


def log(**kw):
    kw["t"] = round(time.time(), 3)
    out.write(json.dumps(kw) + "\n")


root = tk.Tk()
root.title("Freefall input test fixture")
root.geometry("760x520+240+180")
root.attributes("-topmost", True)
root.configure(bg="#1b2434")
tk.Label(root, text="Freefall input test - safe to ignore, closes itself", bg="#1b2434", fg="white",
         font=("Segoe UI", 12)).pack(pady=6)
entry = tk.Entry(root, font=("Consolas", 14), width=40)
entry.pack(pady=6)
canvas = tk.Canvas(root, width=700, height=380, bg="#26324a", highlightthickness=0)
canvas.pack(pady=6)
for i in range(0, 700, 50):
    canvas.create_line(i, 0, i, 380, fill="#33415e")
for j in range(0, 380, 50):
    canvas.create_line(0, j, 700, j, fill="#33415e")


def rel(e):
    return [e.x_root - canvas.winfo_rootx(), e.y_root - canvas.winfo_rooty()]


canvas.bind("<Button-1>", lambda e: log(ev="left_down", at=rel(e)))
canvas.bind("<ButtonRelease-1>", lambda e: log(ev="left_up", at=rel(e)))
canvas.bind("<Double-Button-1>", lambda e: log(ev="double", at=rel(e)))
canvas.bind("<Button-3>", lambda e: log(ev="right_down", at=rel(e)))
canvas.bind("<B1-Motion>", lambda e: log(ev="drag", at=rel(e)))
canvas.bind("<MouseWheel>", lambda e: log(ev="wheel", delta=e.delta, at=rel(e)))
canvas.bind("<Motion>", lambda e: log(ev="move", at=rel(e)))


def keylog(e):
    log(ev="key", keysym=e.keysym, state=e.state, text=entry.get())


entry.bind("<KeyRelease>", keylog)
entry.bind("<<Paste>>", lambda e: root.after(50, lambda: log(ev="paste", text=entry.get())))


def ready():
    root.update_idletasks()
    log(ready=True, canvas=[canvas.winfo_rootx(), canvas.winfo_rooty(), canvas.winfo_width(), canvas.winfo_height()],
        entry=[entry.winfo_rootx(), entry.winfo_rooty(), entry.winfo_width(), entry.winfo_height()])


def poll_text():
    log(ev="text", text=entry.get())
    root.after(250, poll_text)


root.after(600, ready)
root.after(800, poll_text)
root.after(90_000, root.destroy)
root.mainloop()
