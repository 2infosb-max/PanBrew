"""Reads which tracks are selected (and the selection's timecode) through Avid's
scripting link (PTSL, Pro Tools 2023.3+). PTSL can't set pan on 2024.6, so the
actual panning is done in ptui.py; this side only reads."""
import logging
import threading

log = logging.getLogger("panbrew.ptsl")
COMPANY, APP = "Sound Brewery", "PanBrew"

CHANNELS = {"mono": 1, "stereo": 2, "lcr": 3, "lcrs": 4, "quad": 4, "5_0": 5, "5_1": 6,
            "6_0": 6, "6_1": 7, "7_0": 7, "7_1": 8}


def _enum_name(enum, value):
    try:
        return enum.Name(value)
    except Exception:
        return str(value)


def explain(e):
    s = f"{type(e).__name__} {e}"
    if "UNAVAILABLE" in s or "onnect" in s:
        return "Can't reach Pro Tools' scripting link. Open Pro Tools (2023.3 or newer) with your session."
    if "PERMISSION" in s.upper() or "UNAUTHENTICATED" in s:
        return "Pro Tools refused PanBrew. If Pro Tools asks to allow PanBrew, click Allow."
    return f"Pro Tools said: {str(e)[:300]}"


class Link:
    def __init__(self, engine_factory=None):
        self._factory = engine_factory
        self.e = None
        self.lock = threading.Lock()

    def _engine(self):
        if self.e is None:
            if self._factory:
                self.e = self._factory()
            else:
                import ptsl
                self.e = ptsl.Engine(company_name=COMPANY, application_name=APP)
        return self.e

    def reset(self):
        try:
            if self.e is not None:
                self.e.close()
        except Exception:
            pass
        self.e = None

    def selection(self):
        """{'session', 'tracks': [{name, format, channels, kind}], 'in', 'out'}"""
        from ptsl import PTSL_pb2 as pt
        with self.lock:
            for attempt in (1, 2):
                try:
                    e = self._engine()
                    name = ""
                    try:
                        name = e.session_name()
                    except Exception:
                        pass
                    if not name:
                        raise RuntimeError("no session")
                    out = []
                    for t in e.track_list():
                        sel = _enum_name(pt.TrackAttributeState, t.track_attributes.is_selected).lower()
                        if "set" not in sel:          # SetExplicitly / SetImplicitly / both
                            continue
                        kind = _enum_name(pt.TrackType, t.type).lower().replace("ttype_", "").replace("tt_", "")
                        if any(k in kind for k in ("video", "marker", "folder", "midi", "instrument", "vca", "master")):
                            continue
                        f = _enum_name(pt.TrackFormat, t.format).lower().replace("tformat_", "").replace("tf_", "")
                        out.append({"name": t.name, "format": f, "channels": CHANNELS.get(f, 1),
                                    "kind": kind, "index": t.index})
                    out.sort(key=lambda t: t["index"])
                    tin = tout = ""
                    try:
                        tin, tout = e.get_timeline_selection()
                    except Exception as err:
                        log.info("timeline selection: %s", err)
                    return {"ok": True, "session": name, "tracks": out, "in": tin, "out": tout}
                except Exception as err:
                    log.warning("PTSL selection (try %d): %s", attempt, err)
                    self.reset()
                    if attempt == 2:
                        msg = ("Pro Tools is open but no session is loaded." if "no session" in str(err)
                               else explain(err))
                        return {"ok": False, "error": msg, "tracks": []}
