"""PanBrew's local server: the page talks to it, it talks to Pro Tools."""
import json
import logging
import os
import subprocess
import sys
import threading

from flask import Flask, jsonify, request, send_from_directory

from . import __version__
from . import pan as panmod
from . import ptui
from .ptsl_link import Link

BUILD_DATE = "2026-12-01"
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(os.path.expanduser("~"), "Library", "Logs")
DATA_DIR = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "PanBrew")
os.makedirs(DATA_DIR, exist_ok=True)
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
PRESETS_PATH = os.path.join(DATA_DIR, "my_presets.json")
log = logging.getLogger("panbrew.app")

app = Flask(__name__)
link = Link()
busy = threading.Lock()
_mac = None

DEFAULT_SETTINGS = {
    "format": "5.1",
    "manage_automation_window": True,
    "use_preview": False,
    "enter_key": "keypad",
    "fr_front_positive": True,
    "step_delay": 0.08,
    "close_output_windows": True,
    "event_target": "hid",
}


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(load_json(SETTINGS_PATH, {}))
    return s


def mac():
    global _mac
    if _mac is None:
        from .ax import Mac
        _mac = Mac()
    _mac.event_target = settings().get("event_target", "hid")
    return _mac


def reveal(path):
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", path] if os.path.exists(path) else ["open", os.path.dirname(path)])


@app.route("/")
def index():
    return send_from_directory(HERE, "index.html")


@app.route("/api/status")
def status():
    out = {"version": __version__, "build": BUILD_DATE, "mac": sys.platform == "darwin",
           "trusted": False, "protools": "", "settings": settings(),
           "presets": panmod.PRESETS, "my_presets": load_json(PRESETS_PATH, [])}
    if out["mac"]:
        try:
            m = mac()
            out["trusted"] = m.trusted()
            out["protools"] = m.protools_name()
        except Exception as e:
            log.exception("status")
            out["error"] = str(e)
    return jsonify(out)


@app.route("/api/selection")
def selection():
    return jsonify(link.selection())


@app.route("/api/notes", methods=["POST"])
def notes():
    d = request.get_json(force=True) or {}
    return jsonify({"notes": panmod.theatre_notes(d.get("settings", {}), d.get("format", "5.1"))})


@app.route("/api/apply", methods=["POST"])
def apply():
    d = request.get_json(force=True) or {}
    if not busy.acquire(blocking=False):
        return jsonify({"ok": False, "error": "PanBrew is already applying a pan."}), 409
    try:
        tracks = d.get("tracks")
        sel = None
        if not tracks:
            sel = link.selection()
            if not sel.get("ok"):
                return jsonify({"ok": False, "error": sel.get("error")}), 400
            tracks = sel["tracks"]
            if not tracks:
                return jsonify({"ok": False, "error": "No tracks selected in Pro Tools. Select the clips you want to pan, then Apply."}), 400
            if sel.get("in") and sel.get("in") == sel.get("out") and d.get("write", True):
                return jsonify({"ok": False, "error": "Nothing is selected on the timeline. Click a clip (or drag across clips) in Pro Tools first."}), 400
        too_wide = [t["name"] for t in tracks if int(t.get("channels") or 1) > 2]
        if too_wide:
            return jsonify({"ok": False, "error": "PanBrew pans mono and stereo tracks. These are wider: " + ", ".join(too_wide)}), 400
        ui = ptui.ProToolsUI(mac(), settings())
        rep = ui.apply(tracks, d.get("settings", {}), write=bool(d.get("write", True)))
        rep["ok"] = True
        rep["selection"] = sel
        log.info("apply done: %s", json.dumps(rep)[:2000])
        return jsonify(rep)
    except ptui.PanError as e:
        log.warning("apply: %s", e)
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception as e:
        log.exception("apply failed")
        return jsonify({"ok": False, "error": f"Something went wrong: {e}. Use 'Show logs' and send me PanBrew.log."}), 500
    finally:
        busy.release()


@app.route("/api/allow", methods=["POST"])
def allow():
    if sys.platform != "darwin":
        return jsonify({"ok": False})
    ok = mac().trusted(prompt=True)
    if not ok:
        subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])
    return jsonify({"ok": ok})


@app.route("/api/scan", methods=["POST"])
def scan():
    try:
        text = ptui.ProToolsUI(mac(), settings()).scan()
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    path = os.path.join(LOG_DIR, "PanBrew-scan.txt")
    with open(path, "w") as f:
        f.write(text)
    reveal(path)
    return jsonify({"ok": True, "path": path, "lines": text.count("\n") + 1})


@app.route("/api/logs", methods=["POST"])
def logs():
    reveal(os.path.join(LOG_DIR, "PanBrew.log"))
    return jsonify({"ok": True})


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "POST":
        d = request.get_json(force=True) or {}
        s = settings()
        for k, v in d.items():
            if k in DEFAULT_SETTINGS:
                s[k] = type(DEFAULT_SETTINGS[k])(v) if not isinstance(DEFAULT_SETTINGS[k], bool) else bool(v)
        save_json(SETTINGS_PATH, s)
    return jsonify(settings())


@app.route("/api/presets", methods=["POST"])
def api_presets():
    d = request.get_json(force=True) or {}
    mine = load_json(PRESETS_PATH, [])
    if d.get("delete"):
        mine = [p for p in mine if p.get("id") != d["delete"]]
    elif d.get("preset"):
        p = dict(panmod.normalise(d["preset"]))
        p["name"] = str(d["preset"].get("name") or "My preset")[:40]
        p["id"] = "my_" + str(abs(hash(p["name"] + str(len(mine)))) % 10 ** 8)
        p["group"] = "Mine"
        mine.append(p)
    save_json(PRESETS_PATH, mine)
    return jsonify(mine)
