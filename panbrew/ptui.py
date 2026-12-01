"""Drives Pro Tools' own windows to pan the selected clips — the same steps a mixer does by hand:

  1. Automation window: write-enable only PAN (everything else is put back afterwards).
  2. For each selected track: open its Output window and type the pan values into
     the panner's number fields (Front, Rear, F/R, divergence, Center %).
  3. Edit ▸ Automation ▸ Write to All Enabled — writes those values over the edit
     selection only, so the pan changes exactly at the clip boundaries.
  4. Close the Output windows PanBrew opened and put the Automation window back.

Works on Pro Tools versions without the newer automation scripting commands
(e.g. 2024.6). Pro Tools must be allowed by macOS Accessibility (System Settings).
"""
import logging
import re
import time

from . import ax
from . import pan as panmod

log = logging.getLogger("panbrew.ptui")

AUTO_KEYS = ("volume", "pan", "mute", "plugin", "send_level", "send_pan", "send_mute")


class PanError(Exception):
    """A problem with a message the user can act on."""


def low(s):
    return (s or "").lower()


def label(el):
    """Everything an element calls itself, for matching."""
    return " ".join(x for x in (el.title, el.description, str(el.attr("AXHelp") or "")) if x).strip()


def iter_walk(el, pred=None, depth=8, limit=4000):
    """Descendants breadth first (so things near the top are found fast), optionally filtered."""
    queue, seen = [(el, 0)], 0
    while queue and seen < limit:
        node, d = queue.pop(0)
        seen += 1
        if d > 0 and (pred is None or pred(node)):
            yield node
        if d < depth:
            try:
                queue.extend((c, d + 1) for c in node.children())
            except Exception:
                pass


def walk(el, pred=None, depth=8, limit=4000):
    return list(iter_walk(el, pred, depth, limit))


def first(el, pred, depth=8, limit=4000):
    return next(iter_walk(el, pred, depth, limit), None)


def parse_number(v):
    """Read a Pro Tools number display: '-100', '<100', '100>', '100%', 'F 80' ..."""
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip()
    m = re.search(r"-?\d+(\.\d+)?", s)
    if not m:
        return None
    n = float(m.group(0))
    if s.startswith("<") and n > 0:
        n = -n
    return n


def classify_field(name):
    """Which panner control a number field is, from its accessibility title."""
    t = low(name).replace("-", "/").replace("_", " ")
    div = "div" in t
    both = ("front/rear" in t or "f/r" in t or "front rear" in t or re.search(r"\bfr\b", t) is not None)
    if "lfe" in t:
        return "lfe"
    if "center" in t or "centre" in t:
        return "center"
    if div:
        if both:
            return "div_fr"
        if "rear" in t:
            return "div_rear"
        if "front" in t:
            return "div_front"
        return None
    if both:
        return "fr"
    if "rear" in t:
        return "rear"
    if "front" in t:
        return "front"
    if t.startswith("pan") or " pan" in t:
        return "front"      # stereo-output panner: a single pan field
    return None


def classify_auto_button(name):
    t = low(name)
    if "preview" in t and "punch" not in t and "suspend" not in t:
        return "preview"
    if "send" in t:
        if "level" in t or "volume" in t:
            return "send_level"
        if "pan" in t:
            return "send_pan"
        if "mute" in t:
            return "send_mute"
        return None
    if "volume" in t:
        return "volume"
    if "plug" in t:
        return "plugin"
    if "mute" in t:
        return "mute"
    if re.search(r"\bpan\b", t):
        return "pan"
    return None


ON_WORDS = ("1", "true", "on", "selected", "enabled", "yes", "checked", "active")
OFF_WORDS = ("0", "false", "off", "", "none", "disabled", "no", "unchecked", "inactive")


def button_state(el):
    """True/False when we can tell if a toggle button is lit, None when we can't."""
    v = el.attr("AXValue")
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if v is not None:
        s = low(str(v)).strip()
        if s in ON_WORDS:
            return True
        if s in OFF_WORDS:
            return False
    sel = el.attr("AXSelected")
    if isinstance(sel, bool):
        return sel
    return None


class ProToolsUI:
    def __init__(self, mac, settings=None):
        self.mac = mac
        self.s = {
            "manage_automation_window": True,   # switch Automation window to PAN only, then restore
            "use_preview": False,               # use Preview mode while setting values
            "enter_key": "keypad",              # how to confirm a typed value: keypad | return
            "fr_front_positive": True,          # F/R +100 = front
            "step_delay": 0.08,
            "close_output_windows": True,
        }
        if settings:
            self.s.update({k: v for k, v in settings.items() if k in self.s})
        self.steps = []
        self.app = None
        self.pid = None

    # ------------------------------------------------------------ helpers
    def note(self, msg):
        log.info(msg)
        self.steps.append(msg)

    def pause(self, k=1.0):
        time.sleep(self.s["step_delay"] * k)

    def connect(self):
        if not self.mac.trusted():
            raise PanError("macOS hasn't allowed PanBrew to control Pro Tools yet. Click 'Allow control' "
                           "and switch PanBrew on in System Settings ▸ Privacy & Security ▸ Accessibility.")
        self.pid = self.mac.protools_pid()
        if not self.pid:
            raise PanError("Pro Tools isn't running. Open Pro Tools with your session first.")
        self.app = self.mac.app_element(self.pid)
        return self.app

    def windows(self):
        return self.app.windows()

    def window_titled(self, prefix):
        for w in self.windows():
            if w.title.startswith(prefix):
                return w
        return None

    # ------------------------------------------------------------ menus
    def menu_item(self, path):
        """Find a menu item by a path of title prefixes, e.g. ['Edit', 'Automation', 'Write to All Enabled']."""
        bar = self.app.child_attr("AXMenuBar")
        if bar is None:
            return None
        node = bar
        for i, want in enumerate(path):
            found = None
            items = node.children()
            # menu bar items / menu items hold their submenu as the single child
            for it in items:
                if it.role == "AXMenu":
                    items = it.children()
                    break
            for it in items:
                if low(it.title).startswith(low(want)):
                    found = it
                    break
            if found is None:
                return None
            node = found
        return node

    def press_menu(self, path):
        item = self.menu_item(path)
        if item is None:
            return False
        if not item.enabled:
            raise PanError(f"Pro Tools has '{' ▸ '.join(path)}' greyed out right now.")
        item.press()
        return True

    # ------------------------------------------------------------ automation window
    def automation_window(self, open_it=True):
        w = self.window_titled("Automation")
        if w is not None or not open_it:
            return w
        if not self.press_menu(["Window", "Automation"]):
            self.mac.key(ax.KEYCODES["4"], ax.FLAG_CMD, self.pid)       # Window ▸ Automation is ⌘4
        for _ in range(30):
            self.pause(0.5)
            w = self.window_titled("Automation")
            if w is not None:
                return w
        return None

    def automation_buttons(self, w):
        out = {}
        for el in walk(w, lambda e: e.role in ("AXButton", "AXCheckBox", "AXRadioButton"), depth=6):
            key = classify_auto_button(label(el))
            if key and key not in out:
                out[key] = el
        return out

    def set_button(self, el, want):
        st = button_state(el)
        if st is None or st == want:
            return st
        el.press()
        self.pause()
        return button_state(el)

    def prepare_automation(self):
        """Write-enable PAN only. Returns what to put back afterwards."""
        if not self.s["manage_automation_window"]:
            self.note("Automation window left as you set it (Settings).")
            return None
        w = self.automation_window()
        if w is None:
            raise PanError("Couldn't open Pro Tools' Automation window (Window ▸ Automation). Open it once, then Apply again.")
        btns = self.automation_buttons(w)
        if "pan" not in btns:
            raise PanError("Couldn't find the PAN button in Pro Tools' Automation window. "
                           "Use 'Scan Pro Tools' in PanBrew and send me the scan file.")
        before = {k: button_state(b) for k, b in btns.items()}
        unknown = [k for k in AUTO_KEYS if k in btns and before.get(k) is None]
        if unknown:
            raise PanError("PanBrew can't tell whether these Automation window buttons are lit: "
                           + ", ".join(unknown) + ". In Settings, untick 'Switch the Automation window to PAN only' "
                           "and leave only PAN lit yourself, or send me a scan.")
        for k in AUTO_KEYS:
            if k in btns:
                now = self.set_button(btns[k], k == "pan")
                if now != (k == "pan"):
                    raise PanError(f"Couldn't switch the Automation window's {k.replace('_', ' ')} button.")
        if self.s["use_preview"] and "preview" in btns:
            self.set_button(btns["preview"], True)
        self.note("Automation window: only PAN write-enabled" + (" + Preview" if self.s["use_preview"] else ""))
        return {"window": w, "buttons": btns, "before": before}

    def restore_automation(self, saved):
        if not saved:
            return
        btns, before = saved["buttons"], saved["before"]
        for k, b in btns.items():
            if before.get(k) is not None:
                try:
                    self.set_button(b, before[k])
                except Exception as e:
                    log.warning("restore %s: %s", k, e)
        self.note("Automation window put back as it was")

    # ------------------------------------------------------------ tracks / output windows
    def track_group(self, track_name):
        for wp in ("Edit:", "Mix:"):
            w = self.window_titled(wp)
            if w is None:
                continue
            want = track_name + " - "
            g = first(w, lambda e: e.role == "AXGroup" and e.title.startswith(want), depth=6, limit=20000)
            if g is not None:
                return g, wp
        return None, None

    def output_button(self, group):
        return first(group, lambda e: e.role in ("AXButton", "AXCheckBox") and "output window" in low(label(e)),
                     depth=5, limit=3000)

    def pan_fields(self, win, limit=3000):
        found = {}
        for el in walk(win, lambda e: e.role in ("AXTextField", "AXStaticText", "AXButton"), depth=7, limit=limit):
            name = label(el)
            if "numerical" not in low(name):
                continue
            key = classify_field(name)
            if key:
                found.setdefault(key, []).append(el)
        for k in found:                     # left channel first (left side of the window)
            found[k].sort(key=lambda e: (e.frame() or (0, 0, 0, 0))[0])
        return found

    def is_output_window(self, w):
        if w.title.startswith(("Edit:", "Mix:")):      # the big main windows are never Output windows
            return False
        return bool(self.pan_fields(w, limit=1500).get("front"))

    def open_output_window(self, track_name):
        group, where = self.track_group(track_name)
        if group is None:
            raise PanError(f"Couldn't find track '{track_name}' in the Edit or Mix window. "
                           "Make sure it's shown (not hidden) and the Edit window is open.")
        btn = self.output_button(group)
        if btn is None:
            raise PanError("Couldn't find the Output window button on track "
                           f"'{track_name}'. In Pro Tools choose View ▸ Edit Window Views ▸ I/O, then Apply again.")
        before = [w for w in self.windows() if self.is_output_window(w)]
        btn.press()
        for _ in range(40):
            self.pause(0.5)
            cands = [w for w in self.windows() if self.is_output_window(w)]
            for w in cands:
                if track_name in w.title:
                    return w, not any(w.same(b) for b in before)
            new = [w for w in cands if not any(w.same(b) for b in before)]
            if len(new) == 1:
                return new[0], True
        # The button may have closed an Output window that was already open: open it again
        cands = [w for w in self.windows() if self.is_output_window(w)]
        if len(cands) < len(before):
            btn.press()
            for _ in range(40):
                self.pause(0.5)
                for w in self.windows():
                    if self.is_output_window(w) and not any(w.same(b) for b in cands):
                        return w, False
        if len(cands) == 1:
            return cands[0], False
        raise PanError(f"The Output window for '{track_name}' didn't open. Is the track's output a 5.1 / 7.1 path?")

    def close_window(self, w):
        btn = w.child_attr("AXCloseButton")
        if btn is not None:
            try:
                btn.press()
            except Exception as e:
                log.warning("close window: %s", e)

    def field_focused(self, field):
        """True/False if Pro Tools says whether the field is being edited, None if it doesn't say."""
        if field.attr("AXFocused") is True:
            return True
        f = self.app.child_attr("AXFocusedUIElement")
        if f is None:
            return None
        return field.same(f)

    def type_into(self, field, text):
        """Put a panner number field into typing mode, type the value, confirm it.
        Never types unless the field is (or may be) in typing mode: stray digits / Enter
        are shortcuts in Pro Tools. Returns (shown value, matched)."""
        want = float(text)
        last = None
        for how in ("press", "click"):
            if how == "press":
                try:
                    field.press()
                except Exception:
                    continue
            else:
                fr = field.frame()
                if not fr:
                    continue
                self.mac.click(fr[0] + fr[2] / 2, fr[1] + fr[3] / 2)
            self.pause()
            if self.field_focused(field) is False:
                log.info("field not in typing mode after %s", how)
                continue
            self.mac.type_text(text, self.pid)
            self.mac.key(ax.KEY_ENTER_PAD if self.s["enter_key"] == "keypad" else ax.KEY_RETURN, 0, self.pid)
            self.pause(1.5)
            last = field.value
            n = parse_number(last)
            if n is None or abs(abs(n) - abs(want)) <= 1:
                return last, True
            log.info("field shows %r after %s, wanted %s", last, how, text)
        return last, False

    def set_track_pan(self, win, values_per_channel):
        fields = self.pan_fields(win)
        if not fields.get("front"):
            raise PanError("This Output window has no surround pan fields.")
        result = []
        order = ("front", "rear", "fr", "div_front", "div_rear", "div_fr", "center")
        for ch, vals in enumerate(values_per_channel):
            got = {}
            for key in order:
                lst = fields.get(key) or []
                if ch >= len(lst):
                    continue
                shown, ok = self.type_into(lst[ch], vals[key])
                got[key] = {"want": vals[key], "shown": None if shown is None else str(shown), "ok": ok}
            result.append(got)
        return result

    # ------------------------------------------------------------ the whole job
    def apply(self, tracks, settings, write=True):
        """tracks: [{"name": str, "channels": int}] — the selected tracks."""
        self.steps = []
        if not tracks:
            raise PanError("No tracks selected in Pro Tools. Select the clips you want to pan, then Apply.")
        self.connect()
        self.mac.activate_protools()
        self.pause(2)
        saved = None
        report = {"tracks": [], "written": False}
        opened = []
        try:
            if write:
                saved = self.prepare_automation()
            for t in tracks:
                ch = max(1, min(2, int(t.get("channels") or 1)))
                vals = panmod.channel_values(settings, ch, self.s["fr_front_positive"])
                win, we_opened = self.open_output_window(t["name"])
                win.raise_window()
                if we_opened:
                    opened.append(win)
                got = self.set_track_pan(win, vals)
                bad = [f"{k} (wanted {v['want']}, shows {v['shown']})" for c in got for k, v in c.items() if not v["ok"]]
                if bad and write:
                    raise PanError(f"Couldn't set the panner on '{t['name']}' ({'; '.join(bad)}). Nothing was written. "
                                   "Try Settings ▸ Speed ▸ Careful, or send me a Scan.")
                report["tracks"].append({"name": t["name"], "channels": ch, "values": got, "warnings": bad})
                self.note(f"{t['name']}: panner set" + (f" — check: {', '.join(bad)}" if bad else ""))
            if write:
                if not self.press_menu(["Edit", "Automation", "Write to All Enabled"]):
                    self.mac.key(ax.KEYCODES["/"], ax.FLAG_CMD | ax.FLAG_OPT, self.pid)
                    self.note("Write to All Enabled (⌥⌘/)")
                else:
                    self.note("Edit ▸ Automation ▸ Write to All Enabled")
                self.pause(3)
                report["written"] = True
        finally:
            if saved and self.s["use_preview"] and "preview" in saved["buttons"]:
                try:
                    self.set_button(saved["buttons"]["preview"], False)
                except Exception:
                    pass
            try:
                self.restore_automation(saved)
            except Exception as e:
                log.warning("restore failed: %s", e)
            if self.s["close_output_windows"]:
                for w in opened:
                    self.close_window(w)
            self.mac.activate_self()
        report["steps"] = list(self.steps)
        return report

    # ------------------------------------------------------------ diagnostics
    def scan(self, max_nodes=6000):
        """Text dump of Pro Tools' windows (titles, roles, values) for troubleshooting."""
        self.connect()
        lines, count = [], [0]

        def dump(el, d):
            if count[0] >= max_nodes:
                return
            count[0] += 1
            fr = el.frame()
            frs = f" @{int(fr[0])},{int(fr[1])} {int(fr[2])}x{int(fr[3])}" if fr else ""
            v = el.attr("AXValue")
            vs = "" if v is None else f" value={str(v)[:40]!r}"
            lines.append("  " * d + f"{el.role}{('/' + el.subrole) if el.subrole else ''} "
                         f"title={el.title!r} desc={el.description!r}{vs}{frs} actions={el.actions()}")
            if d < 9:
                for c in el.children():
                    dump(c, d + 1)

        lines.append(f"Pro Tools: {self.mac.protools_name()} (pid {self.pid})")
        for w in self.windows():
            lines.append("=" * 60)
            dump(w, 0)
        lines.append("=" * 60 + "\nMENU Edit ▸ Automation:")
        auto = self.menu_item(["Edit", "Automation"])
        if auto is not None:
            for c in auto.children():
                for it in c.children():
                    lines.append(f"  {it.title!r} enabled={it.enabled}")
        return "\n".join(lines)
