"""Starts PanBrew as a normal Mac app: the page opens in its own window,\nand closing the window quits the app."""
import logging
import os
import socket
import sys
import threading
import time

LOG_DIR = os.path.join(os.path.expanduser("~"), "Library", "Logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_PATH = os.path.join(LOG_DIR, "PanBrew.log")
if getattr(sys, "frozen", False) and not os.environ.get("PANBREW_SELFTEST"):
    # A .app has no Terminal: everything printed or logged goes to one log file.
    _log = open(LOG_PATH, "a", buffering=1)
    sys.stdout = sys.stderr = _log
    logging.basicConfig(stream=_log, level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", force=True)
else:
    logging.basicConfig(filename=LOG_PATH, level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
if os.path.exists(os.path.join(LOG_DIR, "PanBrew.debug")):
    # Support switch: write every thread's position to the log after a few seconds.
    import faulthandler
    faulthandler.dump_traceback_later(12, repeat=False, file=sys.stderr)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Api:
    """Things the page can ask the Mac app to do."""
    def open_url(self, url):
        import subprocess
        import webbrowser
        url = str(url)
        if not (url.startswith("https://") or url.startswith("http://") or url.startswith("mailto:")
                or url.startswith("x-apple.systempreferences:")):
            return False
        if sys.platform == "darwin":
            subprocess.run(["open", url])
        else:
            webbrowser.open(url)
        return True


def selftest():
    """Used by the build machine to prove the packaged app really works."""
    import ptsl, grpc, flask  # noqa: F401  (must be inside the app)
    from panbrew import pan, ptui, ptsl_link, app as _app  # noqa: F401
    if sys.platform == "darwin":
        import ApplicationServices, Quartz, AppKit  # noqa: F401
        from panbrew.ax import Mac
        m = Mac()
        print("AX trusted:", m.trusted(), "| Pro Tools:", m.protools_name() or "not running")
    v = pan.channel_values({"x": 0, "y": 55, "width": 100, "center": 20}, 2)
    print("SELFTEST", v[0]["front"], v[1]["front"], v[0]["fr"], v[0]["center"])


def main():
    if os.environ.get("PANBREW_SELFTEST"):
        sys.stdout = sys.__stdout__
        selftest()
        return
    from panbrew.app import app
    port = free_port()
    url = f"http://127.0.0.1:{port}/"
    t = threading.Thread(target=lambda: app.run(host="127.0.0.1", port=port,
                                                threaded=True, debug=False,
                                                use_reloader=False), daemon=True)
    t.start()
    for _ in range(100):                       # wait until the page is being served
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    logging.info("serving at %s", url)
    print(f"serving at {url}", flush=True)
    try:                                       # lets the build machine find and test the window's page
        with open(os.path.join(LOG_DIR, "PanBrew.url"), "w") as f:
            f.write(url)
    except OSError:
        pass
    try:
        import webview
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window("PanBrew", url, js_api=Api(), width=1180, height=860, min_size=(980, 700),
                              background_color="#121212")
        webview.start()
    except Exception:
        logging.exception("app window failed, falling back to the web browser")
        import webbrowser
        webbrowser.open(url)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
