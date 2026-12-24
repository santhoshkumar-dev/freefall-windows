"""What decides whether a person without hands gets into Windows again: read, never changed.

Windows lets no app answer its sign-in, its lock screen or its question for administrator permission. Freefall only says
what is switched on, opens the page of the settings where it is switched, and names what it sees.
"""
import ctypes
import os
import winreg
from ctypes import wintypes as w

VOICE, FACE, PIN, START = "Voice Access before sign-in", "face", "PIN", "Freefall after sign-in"
PAGES = {VOICE: "ms-settings:easeofaccess-speechrecognition", FACE: "ms-settings:signinoptions", PIN: "ms-settings:signinoptions", START: "ms-settings:startupapps"}
WHY = {VOICE: "Voice Access lets you type your PIN by voice after a restart. Look for: start voice access before you sign in.",
       FACE: "With your face you unlock the PC without a word. That needs a camera for Windows Hello.",
       PIN: "Voice Access can enter a PIN by numbers, so that nobody hears it.",
       START: "Then I start by myself after you sign in."}

UAC = ("Windows is asking for administrator permission. I can't answer that. If Voice Access is on, try “show numbers”. "
       "Otherwise somebody has to press the button there. I'll wait.")

ATS = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility"
FACES = r"SOFTWARE\Microsoft\Windows\CurrentVersion\WinBiometric\AccountInfo"
PINS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\Credential Providers\{D6886603-9D2F-4EB2-B667-1971041FA96B}"


def value(hive, path, name):
    """What stands there, or None. Raises OSError when it cannot be read."""
    try:
        with winreg.OpenKey(hive, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


def person():
    """The security identifier of whoever is signed in: Windows keeps faces and PINs under it."""
    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = w.HANDLE
    advapi.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    token, size, text = w.HANDLE(), w.DWORD(), w.LPWSTR()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(token)):
        raise OSError("no token")
    try:
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        data = ctypes.create_string_buffer(size.value)
        if not (advapi.GetTokenInformation(token, 1, data, size, ctypes.byref(size)) and
                advapi.ConvertSidToStringSidW(ctypes.c_void_p.from_buffer(data), ctypes.byref(text))):
            raise OSError("no identifier")
        return text.value
    finally:
        kernel.LocalFree(ctypes.cast(text, w.HLOCAL))
        kernel.CloseHandle(token)


def cameras():
    """How many sensors for Windows Hello face there are."""
    library, units, count = ctypes.WinDLL("winbio"), ctypes.c_void_p(), ctypes.c_size_t()
    if library.WinBioEnumBiometricUnits(2, ctypes.byref(units), ctypes.byref(count)):
        return 0
    library.WinBioFree(units)
    return count.value


def voice():
    return "on" if "voiceaccess" in str(value(winreg.HKEY_LOCAL_MACHINE, ATS, "Configuration") or "").lower() else "off"


def face():
    kinds = value(winreg.HKEY_LOCAL_MACHINE, rf"{FACES}\{person()}", "EnrolledFactors")
    return ("on" if kinds & 2 else "off") if isinstance(kinds, int) else "can't tell" if cameras() else "off"


def pin():
    return {0: "off", 1: "on"}.get(value(winreg.HKEY_LOCAL_MACHINE, rf"{PINS}\{person()}", "LogonCredsAvailable"), "can't tell")


def start():
    from .settings import starts
    return "on" if starts() else "off"


def check():
    """What is ready for the next sign-in: (point, "on" | "off" | "can't tell"). Only reads."""
    found = []
    for point, look in ((VOICE, voice), (FACE, face), (PIN, pin), (START, start)):
        try:
            found.append((point, look()))
        except (OSError, AttributeError):
            found.append((point, "can't tell"))
    return found


def open_page(point):
    os.startfile(PAGES[point])


def screen_lock():
    """A screen saver that locks the PC. Staying awake does not hold it back."""
    try:
        desktop = [value(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop", name) for name in ("ScreenSaveActive", "ScreenSaverIsSecure", "SCRNSAVE.EXE")]
    except OSError:
        return False
    return desktop[0] == desktop[1] == "1" and bool(desktop[2])


class Process(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD), ("name", w.WCHAR * 260)]


def prompted():
    """Whether Windows asks for administrator permission right now: only then its program for that runs."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Process)]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    every, one = kernel.CreateToolhelp32Snapshot(2, 0), Process(size=ctypes.sizeof(Process))
    if every == ctypes.c_void_p(-1).value:
        return False
    try:
        more = kernel.Process32FirstW(every, ctypes.byref(one))
        while more:
            if one.name.lower() == "consent.exe":
                return True
            more = kernel.Process32NextW(every, ctypes.byref(one))
        return False
    finally:
        kernel.CloseHandle(every)
