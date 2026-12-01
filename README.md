# PanBrew

Theatre panning for Pro Tools — by Karun Prasad · Sound Brewery Studio, Kochi.

Select clips in Pro Tools, pick a position on PanBrew's theatre map (or a preset), click **Apply**. PanBrew sets each selected track's 5.1 / 7.1 surround panner and writes it as automation over the edit selection only.

## Download

Get the `.dmg` from the [Releases page](../../releases/latest) (Apple Silicon or Intel). Install steps are in `READ ME FIRST.txt`.

## How it works

- `panbrew/ptui.py` — drives Pro Tools' own windows through macOS Accessibility (works on Pro Tools 2024.6): Automation window → PAN only, each track's Output window → type Front / Rear / F-R / divergence / Center %, then Edit ▸ Automation ▸ Write to All Enabled, then restores everything.
- `panbrew/ptsl_link.py` — reads the selected tracks and selection timecode through Avid's scripting link (PTSL).
- `panbrew/pan.py` — presets, the map → panner value conversion and theatre notes.
- `panbrew/index.html` — the interface (theatre map with seat coverage), `panbrew/app.py` — local server, `panbrew/desktop.py` — Mac app window.
- `tests/fake_protools.py` — a stand-in Pro Tools used by `tests/apply_test.py`.

Every push to `main` builds the .dmg files on GitHub's Mac machines and publishes them as a release (bump `panbrew/__init__.py` for a new version).

## Run from source

```
python3 -m pip install -r requirements.txt pywebview
python3 -m panbrew.desktop
```
