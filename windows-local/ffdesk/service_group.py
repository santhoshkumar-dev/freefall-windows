"""Own only the service tree started by this panel. Attach before releasing its stdin gate."""

import ctypes as c
from ctypes import wintypes as w


class Basic(c.Structure):
    _fields_ = [
        ("process_time", c.c_longlong),
        ("job_time", c.c_longlong),
        ("flags", w.DWORD),
        ("minimum", c.c_size_t),
        ("maximum", c.c_size_t),
        ("active", w.DWORD),
        ("affinity", c.c_size_t),
        ("priority", w.DWORD),
        ("scheduling", w.DWORD),
    ]


class Extended(c.Structure):
    _fields_ = [("basic", Basic), ("io", c.c_ulonglong * 6), ("memory", c.c_size_t * 4)]


kernel = c.WinDLL("kernel32", use_last_error=True)
kernel.CreateJobObjectW.restype = w.HANDLE
kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
kernel.CloseHandle.argtypes = [w.HANDLE]


class ServiceGroup:
    def __init__(self, process):
        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise c.WinError(c.get_last_error())
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not (
            kernel.SetInformationJobObject(self.handle, 9, c.byref(limits), c.sizeof(limits))
            and kernel.AssignProcessToJobObject(self.handle, int(process._handle))
        ):
            error = c.get_last_error()
            self.close()
            raise c.WinError(error)

    def close(self):
        if self.handle:
            kernel.CloseHandle(self.handle)
            self.handle = None
