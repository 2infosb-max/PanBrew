## PanBrew 1.0.0 — first release

- **Select clips in Pro Tools → pick a position → Apply.** PanBrew sets each selected track's 5.1 / 7.1 panner and writes it over your edit selection only (Edit ▸ Automation ▸ Write to All Enabled with only PAN write-enabled; the Automation window is put back afterwards).
- Works on **Pro Tools 2024.6** and other versions without the newer automation scripting commands: it drives Pro Tools' own Output window, like SoundFlow does.
- **Theatre map** (5.1 or 7.1): drag the dot, Shift for fine moves, double-click for centre screen. Speakers light up with approximate levels.
- **Seat colours** show how each seat hears the pan compared with the mix position (green = same, amber = pulled a little, red = pulled to the nearest speaker).
- **Presets**: Screen (centre, left, right, half left/right), Music (wide front, LCR soft centre, front + bloom, full room, surrounds only), Room (side walls, rear wall, left/right wall), plus your own saved presets.
- Stereo tracks: **Stereo width** spreads the L and R sides; Centre %, front / rear / F-R divergence.
- Plain-words **theatre notes** warn about pans that play badly for some seats.
- **Set panner only** to audition without writing. **Scan Pro Tools** and **Show logs** for troubleshooting.

See READ ME FIRST.txt (in the .dmg) for setup.
