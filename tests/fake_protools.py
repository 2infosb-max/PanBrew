"""A stand-in for Pro Tools' on-screen windows, built from the accessibility
titles Pro Tools uses ('Front Pan Numerical' etc.), so PanBrew's Apply flow
can be tested without a Mac."""
from panbrew import ax


class El:
    def __init__(self, role, title="", desc="", value=None, children=None, frame=(0, 0, 10, 10),
                 on_press=None, subrole="", enabled=True):
        self.role, self.title, self.description = role, title, desc
        self.subrole = subrole
        self._value = value
        self.kids = children or []
        self._frame = frame
        self.on_press = on_press
        self.enabled = enabled
        self.extra = {}

    @property
    def value(self):
        v = self._value() if callable(self._value) else self._value
        return v

    def attr(self, name, default=None):
        if name == "AXValue":
            return self.value
        if name == "AXHelp":
            return None
        return self.extra.get(name, default)

    def children(self):
        k = self.kids() if callable(self.kids) else self.kids
        return list(k)

    def windows(self):
        return self.children()

    def child_attr(self, name):
        return self.extra.get(name)

    def frame(self):
        return self._frame

    def actions(self):
        return ["AXPress"] if self.on_press else []

    def press(self, action="AXPress"):
        if action == "AXRaise":
            return
        if not self.on_press:
            raise ax.AXError("no press")
        self.on_press()

    def set_attr(self, name, value):
        raise ax.AXError("read only")

    def raise_window(self):
        pass

    def same(self, other):
        return other is self


class FakePT:
    def __init__(self, tracks, auto=None, value_style="plain", io_view=True, fields_dead=False):
        # tracks: {name: channels}
        self.tracks = tracks
        self.pan = {n: [dict(front=0.0, rear=0.0, fr=100.0, div_front=100.0, div_rear=100.0,
                             div_fr=100.0, center=100.0) for _ in range(ch)] for n, ch in tracks.items()}
        self.auto = auto or {"volume": True, "pan": True, "mute": True, "plugin": False,
                             "send_level": True, "send_pan": False, "send_mute": True}
        self.preview = False
        self.open_windows = []          # track names with an Output window
        self.focus = None               # (track, ch, key)
        self.buf = ""
        self.written = []               # snapshots written by Write to All Enabled
        self.value_style = value_style
        self.io_view = io_view
        self.auto_open = False
        self.key_log = []
        self.fields_dead = fields_dead      # fields ignore clicks and Pro Tools reports focus elsewhere
        self.elsewhere = El("AXGroup", "Timeline")

    # ---------- window tree
    def _num(self, track, ch, key):
        v = self.pan[track][ch][key]
        if self.value_style == "arrows" and key in ("front", "rear"):
            return f"<{int(abs(v))}" if v < 0 else (f"{int(v)}>" if v > 0 else "0")
        return str(int(v))

    def _field(self, track, ch, key, title):
        def press():
            if self.fields_dead:
                return
            self.focus, self.buf = (track, ch, key), ""
        return El("AXTextField", title, value=lambda: self._num(track, ch, key),
                  frame=(100 + 300 * ch, 100, 40, 16), on_press=press)

    def output_window(self, name):
        kids = []
        for ch in range(self.tracks[name]):
            kids += [
                self._field(name, ch, "front", "Front Pan Numerical"),
                self._field(name, ch, "rear", "Rear Pan Numerical"),
                self._field(name, ch, "fr", "Front/Rear Pan Numerical"),
                self._field(name, ch, "div_front", "Front Divergence Numerical"),
                self._field(name, ch, "div_rear", "Rear Divergence Numerical"),
                self._field(name, ch, "div_fr", "Front/Rear Divergence Numerical"),
                self._field(name, ch, "center", "Center Percentage Numerical"),
            ]
        w = El("AXWindow", f"Output: {name}", children=[El("AXGroup", "Panner", children=kids)])
        w.extra["AXCloseButton"] = El("AXButton", "close", on_press=lambda: self.open_windows.remove(name))
        return w

    def toggle_output(self, name):
        if name in self.open_windows:
            self.open_windows.remove(name)
        else:
            self.open_windows.append(name)

    def edit_window(self):
        groups = []
        for n in self.tracks:
            kids = [El("AXButton", "Track name", value="Selected")]
            if self.io_view:
                kids.append(El("AXButton", "Output Window button", on_press=lambda n=n: self.toggle_output(n)))
            groups.append(El("AXGroup", f"{n} - Audio Track ", children=kids))
        return El("AXWindow", "Edit: Reel 1", children=[El("AXGroup", "Track List", children=groups)])

    def automation_window(self):
        def btn(k, title):
            def press():
                self.auto[k] = not self.auto[k]
            return El("AXCheckBox", title, value=lambda: 1 if self.auto[k] else 0, on_press=press)

        def prev():
            self.preview = not self.preview
        kids = [btn("volume", "Volume"), btn("pan", "Pan"), btn("mute", "Mute"), btn("plugin", "Plug-in"),
                btn("send_level", "Send Level"), btn("send_pan", "Send Pan"), btn("send_mute", "Send Mute"),
                El("AXCheckBox", "Preview", value=lambda: 1 if self.preview else 0, on_press=prev)]
        return El("AXWindow", "Automation", children=kids)

    def windows_list(self):
        ws = [self.edit_window()]
        if self.auto_open:
            ws.append(self.automation_window())
        ws += [self.output_window(n) for n in self.open_windows]
        return ws

    def write_all_enabled(self):
        snap = {"enabled": dict(self.auto), "pan": {n: [dict(c) for c in chs] for n, chs in self.pan.items()}}
        self.written.append(snap)

    def menubar(self):
        def item(title, press=None, sub=None):
            e = El("AXMenuItem" if sub is None or press else "AXMenuBarItem", title, on_press=press,
                   children=[El("AXMenu", children=sub)] if sub else [])
            return e
        auto = [item("Write to Start"), item("Write to All Enabled", press=self.write_all_enabled)]
        edit = El("AXMenuBarItem", "Edit", children=[El("AXMenu", children=[
            El("AXMenuItem", "Undo"), El("AXMenuItem", "Automation", children=[El("AXMenu", children=auto)])])])

        def open_auto():
            self.auto_open = True
        window = El("AXMenuBarItem", "Window", children=[El("AXMenu", children=[
            El("AXMenuItem", "Automation", on_press=open_auto)])])
        return El("AXMenuBar", children=[El("AXMenuBarItem", "Pro Tools"), edit, window])

    def app_el(self):
        a = El("AXApplication", "Pro Tools", children=lambda: self.windows_list())
        a.windows = lambda: self.windows_list()
        a.child_attr = lambda name: (self.menubar() if name == "AXMenuBar" else
                                     self.elsewhere if (name == "AXFocusedUIElement" and self.fields_dead) else None)
        return a

    # ---------- keyboard
    def key(self, code, flags):
        self.key_log.append((code, flags))
        if code in (ax.KEY_ENTER_PAD, ax.KEY_RETURN) and self.focus:
            t, ch, k = self.focus
            self.pan[t][ch][k] = float(self.buf)
            self.focus, self.buf = None, ""
            return
        rev = {v: k for k, v in ax.KEYCODES.items()}
        if flags == 0 and self.focus and code in rev:
            self.buf += rev[code]


class FakeMac:
    def __init__(self, pt, trusted=True):
        self.pt, self._trusted = pt, trusted
        self.event_target = "hid"

    def trusted(self, prompt=False):
        return self._trusted

    def protools_pid(self):
        return 4242

    def protools_name(self):
        return "Pro Tools"

    def app_element(self, pid):
        return self.pt.app_el()

    def activate_protools(self):
        return True

    def activate_self(self):
        pass

    def click(self, x, y, restore=True):
        pass

    def key(self, code, flags=0, pid=None):
        self.pt.key(code, flags)

    def type_text(self, text, pid=None):
        for ch in text:
            self.key(ax.KEYCODES[ch], 0, pid)
