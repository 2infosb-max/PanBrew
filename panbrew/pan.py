"""The pan model: what a position on PanBrew's theatre map means in Pro Tools' surround panner.

Pro Tools' 5.1 / 7.1 Output window (per channel of the track):
  Front position   -100 (L) .. 0 (C) .. +100 (R)
  Rear position    -100 (Ls/Lsr) .. +100 (Rs/Rsr)
  F/R position     +100 = front (screen) .. -100 = rear wall   (flip in Settings if your panner is opposite)
  Front / Rear / F-R divergence  100 = point source .. 0 = spread over neighbouring speakers
  Center %         100 = use the centre speaker fully .. 0 = phantom centre (L+R only)

The map uses x = left/right (-100..100) and y = rear/front (-100..100).
"""

FIELDS = ("front", "rear", "fr", "div_front", "div_rear", "div_fr", "center")

# Presets. width = how far apart the two sides of a stereo track sit (0 = both in one spot).
PRESETS = [
    {"id": "center", "name": "Centre screen", "group": "Screen", "x": 0, "y": 100, "width": 0,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 100,
     "tip": "Anchored to the screen. Every seat hears it from the picture."},
    {"id": "left", "name": "Left screen", "group": "Screen", "x": -100, "y": 100, "width": 0,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 100,
     "tip": "Hard left behind the screen. Seats on the right side hear it well off-axis."},
    {"id": "right", "name": "Right screen", "group": "Screen", "x": 100, "y": 100, "width": 0,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 100,
     "tip": "Hard right behind the screen."},
    {"id": "half_left", "name": "Half left", "group": "Screen", "x": -50, "y": 100, "width": 0,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 100,
     "tip": "Between L and C: holds its place better for side seats than a hard pan."},
    {"id": "half_right", "name": "Half right", "group": "Screen", "x": 50, "y": 100, "width": 0,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 100,
     "tip": "Between C and R."},
    {"id": "music_wide", "name": "Music — wide front", "group": "Music", "x": 0, "y": 100, "width": 100,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 0,
     "tip": "Stereo music on L/R only, centre kept free for dialogue."},
    {"id": "music_lcr", "name": "Music — LCR soft centre", "group": "Music", "x": 0, "y": 100, "width": 100,
     "div_front": 80, "div_rear": 100, "div_fr": 100, "center": 30,
     "tip": "A little centre fills the hole for side seats without masking dialogue."},
    {"id": "music_bloom", "name": "Music — front + bloom", "group": "Music", "x": 0, "y": 55, "width": 100,
     "div_front": 85, "div_rear": 100, "div_fr": 70, "center": 20,
     "tip": "Mostly screen, opening gently into the room. Good default for score."},
    {"id": "music_room", "name": "Music — full room", "group": "Music", "x": 0, "y": 0, "width": 100,
     "div_front": 80, "div_rear": 80, "div_fr": 50, "center": 0,
     "tip": "Wraps the audience. Use for big moments; it pulls attention off the screen."},
    {"id": "music_surround", "name": "Music — surrounds only", "group": "Music", "x": 0, "y": -100, "width": 100,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 0,
     "tip": "Ambient layer behind the audience. Rear rows hear this much louder than front rows."},
    {"id": "sides", "name": "Side walls", "group": "Room", "x": 0, "y": 0, "width": 100,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 0,
     "tip": "In 7.1 this lands on the side surrounds (Lss/Rss)."},
    {"id": "rear", "name": "Rear wall", "group": "Room", "x": 0, "y": -100, "width": 100,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 0,
     "tip": "In 7.1 this is the rear surrounds (Lsr/Rsr); in 5.1 the Ls/Rs arrays."},
    {"id": "left_wall", "name": "Left wall", "group": "Room", "x": -100, "y": 0, "width": 0,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 100,
     "tip": "Off-screen left. Seats near the left wall hear it very close."},
    {"id": "right_wall", "name": "Right wall", "group": "Room", "x": 100, "y": 0, "width": 0,
     "div_front": 100, "div_rear": 100, "div_fr": 100, "center": 100,
     "tip": "Off-screen right."},
]


def clamp(v, lo=-100.0, hi=100.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = 0.0
    return max(lo, min(hi, v))


def normalise(s):
    """Clean a settings dict coming from the page."""
    return {
        "x": clamp(s.get("x", 0)),
        "y": clamp(s.get("y", 100)),
        "width": clamp(s.get("width", 0), 0, 100),
        "div_front": clamp(s.get("div_front", 100), 0, 100),
        "div_rear": clamp(s.get("div_rear", 100), 0, 100),
        "div_fr": clamp(s.get("div_fr", 100), 0, 100),
        "center": clamp(s.get("center", 100), 0, 100),
    }


def fmt(v):
    """Pro Tools fields take whole numbers."""
    return str(int(round(v)))


def channel_values(settings, channels=1, fr_front_positive=True):
    """Values to type into the Output window, one dict per channel (L, R for a stereo track)."""
    s = normalise(settings)
    y = s["y"] if fr_front_positive else -s["y"]
    if channels >= 2:
        w = s["width"]
        xs = [clamp(s["x"] - w), clamp(s["x"] + w)]
        # Wider than the room: keep the spread but slide both sides back inside
        if s["x"] - w < -100:
            xs = [-100.0, clamp(-100 + 2 * w)]
        if s["x"] + w > 100:
            xs = [clamp(100 - 2 * w), 100.0]
    else:
        xs = [s["x"]]
    out = []
    for x in xs:
        out.append({
            "front": fmt(x), "rear": fmt(x), "fr": fmt(y),
            "div_front": fmt(s["div_front"]), "div_rear": fmt(s["div_rear"]),
            "div_fr": fmt(s["div_fr"]), "center": fmt(s["center"]),
        })
    return out


def theatre_notes(settings, fmt_name="5.1"):
    """Plain-words warnings about how a pan will play in a real theatre."""
    s = normalise(settings)
    notes = []
    if s["y"] <= -60:
        notes.append("Mostly behind the audience: back rows hear it much louder than the front rows.")
    elif s["y"] <= 20:
        notes.append("Well out into the room: it will pull eyes off the screen, keep it for big moments.")
    if abs(s["x"]) >= 90 and s["width"] < 20 and s["div_front"] >= 90:
        notes.append("Hard-panned point source: seats along the opposite wall hear it far off to the side.")
    if s["center"] >= 60 and s["width"] >= 60:
        notes.append("Wide stereo with a lot of centre: music in the centre speaker can mask dialogue.")
    if s["width"] >= 60 and s["center"] <= 10 and s["y"] >= 60 and s["div_front"] >= 95:
        notes.append("No centre and tight divergence: side seats can hear a hole in the middle; "
                     "a little centre (20–30 %) or Front divergence ~80 helps.")
    if fmt_name == "7.1" and -40 < s["y"] < 40:
        notes.append("In 7.1 this sits on the side surrounds (Lss/Rss).")
    return notes
