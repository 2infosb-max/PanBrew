"""A small layer over the Mac's Accessibility API (the same system SoundFlow and
Keyboard Maestro use to click buttons and type into other apps).

`Mac()` is the real thing (needs macOS + PyObjC). Tests use a stand-in with the
same methods (tests/fake_protools.py)."""
import logging
import sys
import time

log = logging.getLogger("panbrew.ax")

PT_BUNDLE_IDS = ("com.avid.ProTools", "com.digidesign.ProTools")

# Mac virtual key codes (US layout positions; Pro Tools reads key codes)
KEYCODES = {
    "0": 29, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25,
    "-": 27, ".": 47, "/": 44, "a": 0,
}
KEY_RETURN, KEY_ENTER_PAD, KEY_TAB, KEY_ESC, KEY_DELETE = 36, 76, 48, 53, 51
FLAG_CMD, FLAG_SHIFT, FLAG_OPT, FLAG_CTRL = 1 << 20, 1 << 17, 1 << 19, 1 << 18


class AXError(Exception):
    pass


class Element:
    """One thing on screen in another app (window, button, text field, menu item...)."""

    def __init__(self, ref, AS):
        self.ref = ref
        self._AS = AS

    # ---- reading
    def attr(self, name, default=None):
        try:
            err, v = self._AS.AXUIElementCopyAttributeValue(self.ref, name, None)
        except Exception:
            return default
        if err != 0 or v is None:
            return default
        return v

    def attr_names(self):
        try:
            err, v = self._AS.AXUIElementCopyAttributeNames(self.ref, None)
            return list(v or []) if err == 0 else []
        except Exception:
            return []

    def actions(self):
        try:
            err, v = self._AS.AXUIElementCopyActionNames(self.ref, None)
            return list(v or []) if err == 0 else []
        except Exception:
            return []

    def _wrap(self, v):
        return Element(v, self._AS) if v is not None else None

    def children(self):
        return [Element(c, self._AS) for c in (self.attr("AXChildren") or [])]

    def windows(self):
        return [Element(c, self._AS) for c in (self.attr("AXWindows") or [])]

    def child_attr(self, name):
        return self._wrap(self.attr(name))

    @property
    def role(self):
        return str(self.attr("AXRole") or "")

    @property
    def subrole(self):
        return str(self.attr("AXSubrole") or "")

    @property
    def title(self):
        return str(self.attr("AXTitle") or "")

    @property
    def description(self):
        return str(self.attr("AXDescription") or "")

    @property
    def value(self):
        v = self.attr("AXValue")
        return v if v is None or isinstance(v, (int, float, bool)) else str(v)

    @property
    def enabled(self):
        v = self.attr("AXEnabled")
        return True if v is None else bool(v)

    def _point(self, name, kind):
        v = self.attr(name)
        if v is None:
            return None
        try:
            ok, p = self._AS.AXValueGetValue(v, kind, None)
            return p if ok else None
        except Exception:
            return None

    def frame(self):
        p = self._point("AXPosition", self._AS.kAXValueCGPointType)
        s = self._point("AXSize", self._AS.kAXValueCGSizeType)
        if p is None or s is None:
            return None
        return (float(p.x), float(p.y), float(s.width), float(s.height))

    # ---- acting
    def press(self, action="AXPress"):
        err = self._AS.AXUIElementPerformAction(self.ref, action)
        if err != 0:
            raise AXError(f"{action} failed ({err}) on {self.role} '{self.title}'")

    def set_attr(self, name, value):
        err = self._AS.AXUIElementSetAttributeValue(self.ref, name, value)
        if err != 0:
            raise AXError(f"setting {name} failed ({err})")

    def raise_window(self):
        try:
            self.press("AXRaise")
        except AXError:
            pass

    def same(self, other):
        try:
            return other is not None and bool(self.ref == other.ref)
        except Exception:
            return False


class Mac:
    """Real macOS access: find Pro Tools, read its windows, click and type."""

    def __init__(self):
        if sys.platform != "darwin":
            raise AXError("PanBrew can only control Pro Tools on a Mac.")
        import ApplicationServices as AS
        import Quartz
        import AppKit
        self.AS, self.Q, self.AK = AS, Quartz, AppKit
        self.event_target = "hid"          # "hid" = like a real keyboard; "pid" = straight to Pro Tools

    # ---- permission
    def trusted(self, prompt=False):
        try:
            if prompt:
                return bool(self.AS.AXIsProcessTrustedWithOptions({self.AS.kAXTrustedCheckOptionPrompt: True}))
            return bool(self.AS.AXIsProcessTrusted())
        except Exception:
            log.exception("trust check failed")
            return False

    # ---- apps
    def _running_pt(self):
        ws = self.AK.NSWorkspace.sharedWorkspace()
        for app in ws.runningApplications():
            bid = str(app.bundleIdentifier() or "")
            name = str(app.localizedName() or "")
            if bid in PT_BUNDLE_IDS or name.startswith("Pro Tools"):
                return app
        return None

    def protools_pid(self):
        app = self._running_pt()
        return int(app.processIdentifier()) if app else None

    def protools_name(self):
        app = self._running_pt()
        return str(app.localizedName()) if app else ""

    def app_element(self, pid):
        ref = self.AS.AXUIElementCreateApplication(pid)
        try:
            self.AS.AXUIElementSetMessagingTimeout(ref, 3.0)
        except Exception:
            pass
        return Element(ref, self.AS)

    def activate_protools(self):
        app = self._running_pt()
        if app is None:
            raise AXError("Pro Tools isn't running.")
        app.activateWithOptions_(self.AK.NSApplicationActivateIgnoringOtherApps)
        for _ in range(30):
            if app.isActive():
                return True
            time.sleep(0.05)
        return bool(app.isActive())

    def activate_self(self):
        try:
            self.AK.NSRunningApplication.currentApplication().activateWithOptions_(
                self.AK.NSApplicationActivateIgnoringOtherApps)
        except Exception:
            pass

    # ---- input events
    def _post(self, ev, pid=None):
        if self.event_target == "pid" and pid:
            self.Q.CGEventPostToPid(pid, ev)
        else:
            self.Q.CGEventPost(self.Q.kCGHIDEventTap, ev)

    def mouse_pos(self):
        e = self.Q.CGEventCreate(None)
        p = self.Q.CGEventGetLocation(e)
        return (p.x, p.y)

    def click(self, x, y, restore=True):
        Q = self.Q
        old = self.mouse_pos() if restore else None
        for kind in (Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp):
            ev = Q.CGEventCreateMouseEvent(None, kind, (x, y), Q.kCGMouseButtonLeft)
            Q.CGEventPost(Q.kCGHIDEventTap, ev)
            time.sleep(0.03)
        if old:
            ev = Q.CGEventCreateMouseEvent(None, Q.kCGEventMouseMoved, old, Q.kCGMouseButtonLeft)
            Q.CGEventPost(Q.kCGHIDEventTap, ev)

    def key(self, code, flags=0, pid=None):
        Q = self.Q
        for down in (True, False):
            ev = Q.CGEventCreateKeyboardEvent(None, code, down)
            Q.CGEventSetFlags(ev, flags)
            self._post(ev, pid)
            time.sleep(0.02)

    def type_text(self, text, pid=None):
        for ch in text:
            code = KEYCODES.get(ch)
            if code is None:
                raise AXError(f"can't type '{ch}'")
            self.key(code, 0, pid)
