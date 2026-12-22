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
         50024:"AXRow",50029:"AXCell",50030:"AXTextArea",50031:"AXMenuButton"}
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


def runtime_id(el):
    # IUIAutomationElement.GetRuntimeId returns a caller-owned SAFEARRAY of INT.
    array=P(interface(el,4))
    if not array:
        return None
    try:
        hi,lo=I(),I()
        if aut.SafeArrayGetLBound(array,1,c.byref(lo)) or aut.SafeArrayGetUBound(array,1,c.byref(hi)):
            return None
        n=hi.value-lo.value+1
        raw=P()
        if not 1<=n<=128 or aut.SafeArrayAccessData(array,c.byref(raw)):
            return None
        try:
            return tuple((I*n).from_address(raw.value))
        finally:
            aut.SafeArrayUnaccessData(array)
    finally:
        aut.SafeArrayDestroy(array)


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
        if val.vt==0x2005 and number==30001:
            array = P(val.val)
            raw = P()
            hi, lo = I(), I()
            if aut.SafeArrayGetLBound(array,1,c.byref(lo)) or aut.SafeArrayGetUBound(array,1,c.byref(hi)):
                return None
            n=hi.value-lo.value+1
            if n!=4 or aut.SafeArrayAccessData(array,c.byref(raw)):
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


def inspect(win, *, table=False, timeout=1.25, visit=None, documents=False, chrome_only=False, detailed=False):
    """Bounded control-view walk. Skip entire password subtrees before reading names."""
    deadline = time.monotonic()+timeout
    protected, entries = [], []
    count = 0
    with session(win.hwnd) as (root, walker, engine):
        def walk(el, depth, ancestor="", layer=None, row=None, path=(), container=None):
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
                if (documents or detailed) and kind==50030 and layer is None:
                    layer="document"
                if kind in (50009,50010):
                    layer="menu"
                elif depth and kind==50032:
                    layer="dialog"
                role = ROLES.get(kind)
                if detailed and kind in (50008,50021,50023,50025,50028,50033,50026):
                    role="AXGroup"
                name = prop(el,30005) or ""
                rect = prop(el,30001) if role else None
                if rect and min(rect[2:])>0:
                    entry = dict(role=role, title=name, rect=rect, enabled=prop(el,30010) is True,
                                 id=prop(el,30011) or "", help=prop(el,30013) or "",
                                 ancestor=ancestor if not name else "", layer=layer)
                    if detailed:
                        runtime=runtime_id(el)
                        caps=tuple(key for key,number in (("invoke",30031),("select",30036),
                                   ("expand",30028),("toggle",30041),("scroll",30034),("value",30043),("items",30108))
                                   if prop(el,number) is True)
                        entry.update(runtime=runtime,parent=ancestor,path=path,container=container,
                                     kind=kind,caps=caps,focused=prop(el,30008) is True,
                                     selected=prop(el,30079) if "select" in caps else None,
                                     expanded=prop(el,30070) if "expand" in caps else None,
                                     toggle=prop(el,30086) if "toggle" in caps else None,
                                     scroll=prop(el,30055) if "scroll" in caps else None)
                        if "scroll" in caps:
                            container=runtime
                        if name and role not in FIELDS:
                            path=(*path[-4:],(kind,name[:80],runtime))
                        import re
                        m=re.fullmatch(r"(?:address|location|path)(?: bar)?\s*:\s*(.+)",name,re.I)
                        if m and kind in (50021,50004,50003,50033) and layer is None:
                            entry["location"]=m[1]
                        elif kind==50004 and layer is None and re.fullmatch(r"(?:address(?: and search)? bar|address|location|path)",name,re.I):
                            entry["location"]=prop(el,30045) or ""
                    if documents and layer=="dialog":
                        if role=="AXRow":
                            row=(name,entry["id"])
                        entry["parent_row"]=row
                    if visit and visit(entry,el):
                        return True
                    entries.append(entry)
                ancestor = (name if not detailed or role not in FIELDS else "") or ancestor
            child = interface(walker,4,(P,),el)
            while child:
                old = child
                try:
                    if walk(child,depth+1,ancestor,layer,row,path,container):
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
        if verb=="reveal":
            if "items" not in e["caps"] or not text or len(text)>160:
                return True
            # IUIAutomationItemContainerPattern.FindItemByProperty(Name).
            container=interface(el,16,(I,),10019)
            if not container:
                return True
            alloc=aut.SysAllocString
            alloc.restype=P
            value=alloc(c.c_wchar_p(text))
            item=other=action=None
            try:
                if not value:
                    return True
                def find(start):
                    return interface(container,3,(P,I,VARIANT),start,30005,VARIANT(vt=8,val=value))
                item=find(None)
                if not item:
                    return True
                other=find(item)
                if other or prop(item,30002)!=win.pid or prop(item,30019) is not False or prop(item,30005)!=text:
                    return True
                for prop_id,pattern_id in ((30109,10020),(30035,10017)):
                    if prop(item,prop_id) is True:
                        action=interface(item,16,(I,),pattern_id)
                        if action and guard() and same(expected,e) and runtime_id(el)==expected["runtime"]:
                            call(action,3)
                            outcome="ok"
                        break
            finally:
                release(action)
                release(other)
                release(item)
                aut.SysFreeString(P(value))
                release(container)
        elif verb in ("select","expand","collapse","toggle","invoke","scroll_up","scroll_down"):
            pattern_id,slot={"select":(10010,3),"expand":(10005,3),"collapse":(10005,4),
                             "toggle":(10015,3),"invoke":(10000,3),
                             "scroll_up":(10004,3),"scroll_down":(10004,3)}[verb]
            pattern=interface(el,16,(I,),pattern_id)
            if not pattern:
                outcome="unsupported pattern"
                return True
            try:
                if not guard() or prop(el,30010) is not True or prop(el,30019) is not False:
                    return True
                if verb.startswith("scroll_"):
                    call(pattern,slot,(I,I),2,3 if verb=="scroll_down" else 0)
                else:
                    call(pattern,slot)
                outcome="ok"
            finally:
                release(pattern)
        elif verb=="el_press":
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
    if guard():
        inspect(win,table=True,visit=match,documents=documents,detailed="runtime" in expected)
    return outcome


def same(a,b):
    if "runtime" in a and (not a["runtime"] or any(a.get(k)!=b.get(k) for k in
            ("runtime","kind","path","container","caps","selected","expanded","toggle","scroll","focused"))):
        return False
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
        item = {k:v for k,v in e.items() if k in ("role","title","enabled","id","layer","ancestor","help")}
        item.update(x=round((x-l)*sx),y=round((y-t)*sy),w=max(1,round(w*sx)),h=max(1,round(h*sy)))
        group = (0 if e.get("layer") else 3)+(2 if e["role"]=="AXStaticText" else int(not e["enabled"]))
        rows.append(((group,item["y"]//8,item["x"]),item,e))
    rows.sort(key=lambda row:row[0])
    payload, refs = [],{}
    for n,(_,item,ref) in enumerate(rows[:150],1):
        payload.append(dict(n=n,**item))
        refs[n]=ref
    return payload, refs, len(rows)>150
