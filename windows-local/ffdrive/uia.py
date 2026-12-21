"""Windows UI Automation client. No generated interop library or global desktop tree."""
import ctypes as c
from ctypes import wintypes as w
import time
import uuid
from contextlib import contextmanager
from .a11y import VARIANT, _vt
from . import winutil as wu

P = c.c_void_p
I = c.c_int
ole = c.windll.ole32
aut = c.windll.oleaut32
ROLES = {50000:"AXButton",50002:"AXCheckBox",50003:"AXComboBox",50004:"AXTextField",
         50005:"AXLink",50007:"AXRow",50011:"AXMenuItem",50013:"AXRadioButton",
         50015:"AXSlider",50016:"AXIncrementor",50019:"AXTab",50020:"AXStaticText",
         50029:"AXCell",50030:"AXTextArea",50031:"AXMenuButton"}
FIELDS = {"AXTextArea","AXTextField","AXComboBox"}


def call(ptr, index, argtypes=(), *args):
    if not ptr:
        raise OSError("Missing UI Automation interface")
    fn = c.WINFUNCTYPE(c.c_long, P, *argtypes)(_vt(ptr, index))
    hr = fn(ptr, *args)
    if hr < 0:
        raise OSError("UI Automation failed %08x" % (hr & 0xffffffff))
    return hr


def release(ptr):
    if ptr:
        c.WINFUNCTYPE(c.c_ulong, P)(_vt(ptr,2))(ptr)


def interface(ptr, index, argtypes=(), *args):
    out = P()
    call(ptr, index, (*argtypes, P), *args, c.byref(out))
    return out.value


def prop(el, number):
    val = VARIANT()
    call(el,10,(I,P),number,c.byref(val))
    try:
        if val.vt == 5:
            return c.c_double.from_address(c.addressof(val)+VARIANT.val.offset).value
        if val.vt == 3:
            return val.val & 0xffffffff
        if val.vt == 11:
            return bool(val.val & 0xffff)
        if val.vt == 8 and val.val:
            return c.wstring_at(val.val, min(200, aut.SysStringLen(P(val.val))))
        if val.vt == 0x2005 and number == 30001:
            array = P(val.val)
            raw = P()
            hi, lo = I(), I()
            if aut.SafeArrayGetLBound(array,1,c.byref(lo)) or aut.SafeArrayGetUBound(array,1,c.byref(hi)):
                return None
            if hi.value-lo.value != 3 or aut.SafeArrayAccessData(array,c.byref(raw)):
                return None
            try:
                return tuple(round(n) for n in (c.c_double*4).from_address(raw.value))
            finally:
                aut.SafeArrayUnaccessData(array)
    finally:
        aut.VariantClear(c.byref(val))


@contextmanager
def session(hwnd):
    result = ole.CoInitializeEx(None,0)
    engine = P()
    root = walker = None
    try:
        cls = uuid.UUID("ff48dba4-60ef-4201-aa87-54103eef594e").bytes_le
        iid = uuid.UUID("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee").bytes_le
        if ole.CoCreateInstance(cls,None,1,iid,c.byref(engine)):
            raise OSError("UI Automation unavailable")
        root = interface(engine,6,(P,),hwnd)
        walker = interface(engine,14)
        if not root or not walker:
            raise OSError("Window unavailable")
        yield root, walker, engine
    finally:
        release(walker)
        release(root)
        release(engine)
        if result in (0,1):
            ole.CoUninitialize()


def inspect(win, *, table=False, timeout=1.25, visit=None, documents=False, chrome_only=False):
    """Bounded control-view walk. Skip entire password subtrees before reading names."""
    deadline = time.monotonic()+timeout
    protected, entries = [], []
    count = 0
    with session(win.hwnd) as (root, walker, engine):
        def walk(el, depth, ancestor="", layer=None, row=None):
            nonlocal count
            count += 1
            if count>1600 or depth>45 or time.monotonic()>deadline:
                raise TimeoutError("Accessibility scan incomplete")
            if prop(el,30002)!=win.pid:
                if not depth:
                    raise OSError("Window identity changed")
                return
            if prop(el,30022):
                return
            secure = prop(el,30019)
            if secure is not False:
                rect = prop(el,30001)
                if not rect or min(rect[2:])<=0:
                    raise OSError("Unknown secure field bounds")
                protected.append(rect)
                return
            if table:
                kind = prop(el,30003)
                if chrome_only and kind==50030:
                    return False
                if documents and kind==50030 and layer is None:
                    layer="document"
                if kind in (50009,50010):
                    layer="menu"
                elif depth and kind==50032:
                    layer="dialog"
                role = ROLES.get(kind)
                name = prop(el,30005) or ""
                rect = prop(el,30001) if role else None
                if rect and min(rect[2:])>0:
                    entry = dict(role=role, title=name, rect=rect, enabled=prop(el,30010) is True,
                                 id=prop(el,30011) or "", help=prop(el,30013) or "",
                                 ancestor=ancestor if not name else "", layer=layer)
                    if documents and layer=="dialog":
                        if role=="AXRow":
                            row=(name,entry["id"])
                        entry["parent_row"]=row
                    if visit and visit(entry,el):
                        return True
                    entries.append(entry)
                ancestor = name or ancestor
            child = interface(walker,4,(P,),el)
            while child:
                old = child
                try:
                    if walk(child,depth+1,ancestor,layer,row):
                        return True
                    child = interface(walker,6,(P,),old)
                finally:
                    release(old)
            return False
        found = walk(root,0)
    return protected, entries, found


def masks(win):
    """Have UIA filter for password controls without retrieving document text."""
    result = []
    with session(win.hwnd) as (root, _, engine):
        if prop(root,30002) != win.pid:
            raise OSError("Accessibility identity changed")
        query = interface(engine,23,(I,VARIANT),30019,VARIANT(vt=11,val=-1))
        matches = None
        try:
            matches = interface(root,6,(I,P),7,query)
            count = I()
            call(matches,3,(P,),c.byref(count))
            if count.value>128:
                raise OSError("Too many secure fields")
            for n in range(count.value):
                field = interface(matches,4,(I,),n)
                try:
                    if prop(field,30022):
                        continue
                    rect = prop(field,30001)
                    if not rect or min(rect[2:])<=0:
                        raise OSError("Secure field bounds unavailable")
                    result.append(rect)
                finally:
                    release(field)
        finally:
            release(matches)
            release(query)
    return result


def focus_info(win):
    """Read only focus type and protection. Never request a value for this check."""
    with session(win.hwnd) as (_, _, engine):
        field = interface(engine,8)
        try:
            if not field or prop(field,30002)!=win.pid:
                return None
            if prop(field,30019) is not False:
                return "protected"
            return ROLES.get(prop(field,30003),"other")
        finally:
            release(field)


def perform(win, expected, verb, text, guard, *, documents=False):
    """Invoke supported controls only after identity, geometry and focus revalidation."""
    outcome = "stale_target"
    def match(e, el):
        nonlocal outcome
        if not same(expected,e):
            return False
        if not e["enabled"] or not guard() or prop(el,30019) is not False:
            outcome = "refused: protected or changed target"
            return True
        role = e["role"]
        if verb=="el_press":
            if role not in ("AXButton","AXLink","AXMenuItem"):
                outcome = "pointer"
                return True
            pattern = interface(el,16,(I,),10000)
            if not pattern:
                outcome = "pointer"
                return True
            try:
                if not guard():
                    return True
                call(pattern,3)
                outcome = "ok"
            finally:
                release(pattern)
        elif role in FIELDS or verb=="el_focus":
            call(el,3)
            if not guard() or prop(el,30008) is not True or prop(el,30019) is not False:
                outcome = "refused: focus changed"
            elif verb == "el_focus":
                outcome = "ok"
            elif role == "AXTextField" and not prop(el,30045) and prop(el,30046) is False:
                pattern = interface(el,16,(I,),10002)
                if not pattern:
                    outcome = "keyboard"
                else:
                    try:
                        if not guard() or not prop(el,30008):
                            return True
                        call(pattern,3,(c.c_wchar_p,),text)
                        outcome = "ok" if prop(el,30045)==text else "value unverified"
                    finally:
                        release(pattern)
            else:
                outcome = "keyboard"
        else:
            outcome = "refused: not an editable control"
        return True
    inspect(win,table=True,visit=match,documents=documents)
    return outcome


def same(a,b):
    return (all(a.get(key)==b.get(key) for key in ("role","title","id","enabled","ancestor","layer","parent_row"))
            and all(abs(x-y)<=1 for x,y in zip(a["rect"],b["rect"])))


def numbered(entries, region, width, height):
    l,t,r,b = region
    sx,sy = width/(r-l),height/(b-t)
    rows = []
    for e in entries:
        x,y,w,h = e["rect"]
        if not (l<=x<r and t<=y<b and x+w//2<r and y+h//2<b):
            continue
        item = {k:v for k,v in e.items() if k!="rect"}
        item.update(x=round((x-l)*sx),y=round((y-t)*sy),w=max(1,round(w*sx)),h=max(1,round(h*sy)))
        group = (0 if e.get("layer") else 3)+(2 if e["role"]=="AXStaticText" else int(not e["enabled"]))
        rows.append(((group,item["y"]//8,item["x"]),item,e))
    rows.sort(key=lambda row:row[0])
    payload, refs = [],{}
    for n,(_,item,ref) in enumerate(rows[:150],1):
        payload.append(dict(n=n,**item))
        refs[n]=ref
    return payload, refs, len(rows)>150
