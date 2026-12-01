"""Write PanBrew's real version, build and copyright into PanBrew.app/Contents/Info.plist,
so the Mac's own "About PanBrew" menu, Finder's Get Info and the Dock show the right version
(PyInstaller leaves 0.0.0). Usage: python packaging/set_version.py /path/to/PanBrew.app"""
import os
import plistlib
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def version():
    src = open(os.path.join(ROOT, "panbrew", "__init__.py")).read()
    return re.search(r'__version__\s*=\s*"([^"]+)"', src).group(1)


def build_date():
    src = open(os.path.join(ROOT, "panbrew", "app.py")).read()
    m = re.search(r'BUILD_DATE\s*=\s*"([^"]+)"', src)
    return m.group(1) if m else ""


def apply(app):
    path = os.path.join(app, "Contents", "Info.plist")
    with open(path, "rb") as f:
        pl = plistlib.load(f)
    v, b = version(), build_date()
    copy = "© 2026 Sound Brewery Studio, Kochi. Created by Karun Prasad."
    pl.update({
        "CFBundleName": "PanBrew",
        "CFBundleDisplayName": "PanBrew",
        "CFBundleShortVersionString": v,
        "CFBundleVersion": v,
        "NSHumanReadableCopyright": copy,
        "CFBundleGetInfoString": f"PanBrew {v} — theatre panning for Pro Tools. {copy}",
        "LSMinimumSystemVersion": pl.get("LSMinimumSystemVersion", "11.0"),
        "LSApplicationCategoryType": "public.app-category.music",
    })
    with open(path, "wb") as f:
        plistlib.dump(pl, f)
    print(f"Info.plist: version {v} (build {pl['CFBundleVersion']})")


if __name__ == "__main__":
    apply(sys.argv[1])
