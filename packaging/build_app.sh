#!/bin/bash
# Builds PanBrew.app with PyInstaller (run from the repository root, on a Mac).
set -euo pipefail
python -m PyInstaller --noconfirm --clean --windowed \
  --name PanBrew \
  --icon packaging/icon.png \
  --osx-bundle-identifier in.soundbrewery.panbrew \
  --paths . \
  --add-data "panbrew/index.html:panbrew" \
  --collect-all ptsl \
  --collect-data grpc \
  --hidden-import panbrew.app \
  --hidden-import panbrew.ax \
  --hidden-import panbrew.pan \
  --hidden-import panbrew.ptui \
  --hidden-import panbrew.ptsl_link \
  --hidden-import ApplicationServices \
  --hidden-import Quartz \
  --hidden-import AppKit \
  ${EXTRA_PYI_ARGS:-} \
  packaging/launch.py
python packaging/set_version.py dist/PanBrew.app
