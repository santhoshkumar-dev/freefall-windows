"""Windows capture boundary, numbered accessibility snapshots and frame gate."""
import asyncio
import ctypes as c
from ctypes import wintypes as w
import time
import threading

from PIL import Image, ImageChops, ImageDraw, ImageStat
from freefall.capture.gate import downscale
from freefall.elements import ElementStore
from . import winutil as wu, uia


class FrameGate:
    def __init__(self):
        self.base = None
        self.last = 0.
        self.region = None
        self.dirty = None

    def check(self, image, now):
        thumb = image.convert("L").resize((256,160), Image.Resampling.BILINEAR)
        score = 255.
        bounds = (0,0,256,160)
        if self.base is not None and self.region==image.size:
            difference = ImageChops.difference(thumb,self.base)
            bounds = difference.point([0]*7+[255]*249).getbbox()
            score = ImageStat.Stat(difference).mean[0]
        changed = bool(bounds)
        self.dirty = None
        if changed:
            self.base, self.region = thumb,image.size
            self.dirty = tuple(int(n*extent/den) for n,extent,den in
                               zip(bounds,image.size*2,(256,160,256,160)))
        keep = changed or now-self.last>=1.
        if keep:
            self.last = now
        return keep,changed,score


def redact(image, region, fields):
    left,top,_,_ = region
    canvas = ImageDraw.Draw(image)
    for x,y,width,height in fields:
        canvas.rectangle((x-left-4,y-top-4,x-left+width+4,y-top+height+4),fill="black")
    return image


def intersect(a,b):
    return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])


def stamp(win):
    handle = wu.kernel32.OpenProcess(0x1000,False,win.pid)
    if not handle:
        raise OSError("Cannot verify target process")
    try:
        data = [c.c_ulonglong() for _ in range(4)]
        if not wu.kernel32.GetProcessTimes(handle,*(c.byref(i) for i in data)):
            raise OSError("Cannot verify process creation time")
        return win.hwnd,win.pid,data[0].value
    finally:
        wu.kernel32.CloseHandle(handle)


def bind(name):
    target = next((win for win in wu.top_windows() if win.app.lower()==name.lower()
                   and not wu.user32.IsIconic(win.hwnd)),None)
    if not target or wu.protected_reason(target) or wu.AUTH_TITLE.search(target.title):
        raise ValueError("Private target unavailable or protected")
    return target


def print_window(win, region):
    """Render one HWND into a new black bitmap. Never fall back to a desktop grab."""
    u,g = c.windll.user32,c.windll.gdi32
    P = c.c_void_p
    for fn in (u.GetDC,g.CreateCompatibleDC,g.CreateCompatibleBitmap,g.SelectObject):
        fn.restype = P
    bounds = w.RECT()
    if not u.GetWindowRect(P(win.hwnd),c.byref(bounds)):
        raise OSError("Missing private window")
    width,height = bounds.right-bounds.left,bounds.bottom-bounds.top
    if not (0<width<=16384 and 0<height<=16384 and width*height<50_000_000):
        raise OSError("Invalid private window geometry")
    screen = P(u.GetDC(None))
    dc = P(g.CreateCompatibleDC(screen))
    bmp = P(g.CreateCompatibleBitmap(screen,width,height))
    prev = P(g.SelectObject(dc,bmp))
    try:
        if not dc or not bmp or not prev:
            raise OSError("Private bitmap unavailable")
        g.PatBlt(dc,0,0,width,height,0x42)
        if not u.PrintWindow(P(win.hwnd),dc,2):
            raise OSError("This app cannot be captured privately")
        g.SelectObject(dc,prev)
        header = (c.c_long*10)(40,width,-height,1|(32<<16))
        buf = c.create_string_buffer(width*height*4)
        if g.GetDIBits(dc,bmp,0,height,buf,c.byref(header),0)!=height:
            raise OSError("Private window read failed")
        window = Image.frombytes("RGB",(width,height),buf.raw,"raw","BGRX")
        if not window.getbbox():
            raise OSError("Private window is blank")
        left,top,right,bottom = region
        result = Image.new("RGB",(right-left,bottom-top))
        result.paste(window,(bounds.left-left,bounds.top-top))
        return result
    finally:
        g.SelectObject(dc,prev)
        g.DeleteObject(bmp)
        g.DeleteDC(dc)
        u.ReleaseDC(None,screen)


class Capture:
    name = "protected-windows"

    def __init__(self, target=None, ui_pid=0):
        self.target = target
        self.identity = stamp(target) if target else None
        self.ui_pid = ui_pid
        self.fields = []
        self.rect = None

    def bound(self, front=False):
        if not self.target:
            return None
        win = wu.info(self.target.hwnd)
        if (not win or stamp(win)!=self.identity or wu.user32.IsIconic(win.hwnd)
                or not wu.user32.IsWindowVisible(win.hwnd) or wu.protected_reason(win)
                or wu.AUTH_TITLE.search(win.title) or (front and wu.user32.GetForegroundWindow()!=win.hwnd)):
            raise OSError("Private target changed or is no longer available")
        return win

    def image(self, region):
        if wu.input_desktop().lower()!="default":
            raise OSError("Secure desktop")
        win = self.bound()
        fields = []
        if win:
            fields = uia.masks(win)
            image = print_window(win,region)
            if self.bound().rect!=win.rect:
                raise OSError("Private target moved")
            fields += uia.masks(win)
        else:
            import mss
            left,top,right,bottom = region
            with mss.MSS() as s:
                raw = s.grab(dict(left=left,top=top,width=right-left,height=bottom-top))
                image = Image.frombytes("RGB",raw.size,raw.rgb)
            fg = wu.foreground()
            windows = wu.top_windows()
            if fg and all(i.hwnd!=fg.hwnd for i in windows):
                windows.insert(0,fg)
            covered = []
            for current in windows:
                x,y,r,b = current.rect
                if not intersect(region,current.rect) or wu.user32.IsIconic(current.hwnd):
                    continue
                if self.ui_pid and current.pid==self.ui_pid:
                    continue  # guarded by verified WDA exclusion in the UI
                if any(l<=x and t<=y and right>=r and bottom>=b for l,t,right,bottom in covered):
                    continue
                if wu.AUTH_TITLE.search(current.title) or wu.protected_reason(current):
                    fields.extend(visible_parts(current.rect,covered))
                    continue
                try:
                    fields.extend(uia.masks(current))
                    if current.cls not in ("Qt6121QWindowIcon","Qt6121QToolSaveBits"):
                        covered.append(current.rect)
                except OSError:
                    fields.extend(visible_parts(current.rect,covered))
        self.fields = fields
        return redact(image,region,fields)

    def grab(self, display, max_edge):
        region = (int(display.x),int(display.y),int(display.x+display.width_pt),int(display.y+display.height_pt))
        return downscale(self.image(region),max_edge)

    def safe_point(self, x,y):
        return not any(x0-4<=x<=x0+w+4 and y0-4<=y<=y0+h+4 for x0,y0,w,h in self.fields)


def visible_parts(rect, covers):
    parts=[rect]
    for cover in covers:
        result=[]
        for a,b,c,d in parts:
            if not intersect((a,b,c,d),cover):
                result.append((a,b,c,d))
                continue
            x,y,r,s=cover
            result.extend([(a,b,c,min(d,y)),(a,max(b,s),c,d),
                           (a,max(b,y),min(c,x),min(d,s)),(max(a,r),max(b,y),c,min(d,s))])
        parts=[p for p in result if p[2]>p[0] and p[3]>p[1]]
    return [(a,b,c-a,d-b) for a,b,c,d in parts]


class Tables(ElementStore):
    def __init__(self, capture, ring, emit):
        super().__init__()
        self.capture, self.ring, self.emit = capture,ring,emit
        self.refs = {}

    async def wait_for(self, seq,width,height,timeout=.3):
        frame = self.ring.newest()
        if frame is None or frame.seq!=seq or (frame.width,frame.height)!=(width,height):
            return None
        if self.latest and self.latest.frame_seq==seq and self.latest.fits(width,height):
            return self.latest
        win = self.capture.bound(True)
        start = time.perf_counter()
        try:
            _, entries, _ = await asyncio.wait_for(asyncio.to_thread(uia.inspect,win,table=True),1.6)
            if self.capture.bound(True).rect!=win.rect:
                return None
        except (TimeoutError,OSError):
            self.clear()
            return None
        d=frame.display
        region=(d.x,d.y,d.x+d.width_pt,d.y+d.height_pt)
        rows, refs, truncated = uia.numbered(entries,region,width,height)
        key = f"win-{seq}"
        self.receive(dict(table=key,frame_seq=seq,frame=[width,height],elements=rows,truncated=truncated))
        self.refs[key]=refs
        while len(self.refs)>6:
            del self.refs[next(iter(self.refs))]
        self.emit("elements", count=len(rows),ms=round((time.perf_counter()-start)*1000))
        return self.latest


def enable_layout(backend):
    """Translate printable chord keys for the active thread. Unicode text stays native."""
    from freefall.act import windows as native
    u=wu.user32
    u.GetKeyboardLayout.restype=c.c_void_p
    u.VkKeyScanExW.argtypes=[c.c_wchar,c.c_void_p]
    u.VkKeyScanExW.restype=c.c_short
    post = backend.post
    active = {}
    def mapped(event):
        key = getattr(event,"key",None)
        if event.kind not in ("key_down","key_up") or not key or len(key)!=1:
            return post(event)
        up = event.kind=="key_up"
        if up:
            if key not in active:
                return post(event)
            codes = active.pop(key)
        else:
            thread = u.GetWindowThreadProcessId(u.GetForegroundWindow(),None)
            value = u.VkKeyScanExW(key,u.GetKeyboardLayout(thread))
            if value<0 or value>>8 & ~7:
                raise ValueError("Key unavailable in active layout")
            codes = [vk for bit,vk in ((2,0xA2),(4,0xA5),(1,0xA0))
                     if (value>>8)&bit and not u.GetAsyncKeyState(vk)&0x8000]
            codes.append(value&255)
            active[key]=codes
        inputs=[]
        for vk in reversed(codes) if up else codes:
            inputs.extend(backend._vk_inputs(vk,up=up))
        backend._dispatch(inputs)
    if isinstance(backend,native.WindowsBackend):
        backend.post=mapped
