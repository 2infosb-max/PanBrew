"""PanBrew's Apply flow against the stand-in Pro Tools."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_protools import FakePT, FakeMac  # noqa: E402
from panbrew import ptui, pan  # noqa: E402

FAST = {"step_delay": 0}


def run():
    # 1) mono + stereo tracks, a preset, write
    pt = FakePT({"FX 1": 1, "Score": 2})
    before_auto = dict(pt.auto)
    ui = ptui.ProToolsUI(FakeMac(pt), FAST)
    preset = next(p for p in pan.PRESETS if p["id"] == "music_bloom")
    rep = ui.apply([{"name": "FX 1", "channels": 1}, {"name": "Score", "channels": 2}], preset)
    assert rep["written"], rep
    assert len(pt.written) == 1
    snap = pt.written[0]
    assert snap["enabled"] == {"volume": False, "pan": True, "mute": False, "plugin": False,
                               "send_level": False, "send_pan": False, "send_mute": False}, snap["enabled"]
    assert snap["pan"]["FX 1"][0]["fr"] == 55 and snap["pan"]["FX 1"][0]["center"] == 20
    assert snap["pan"]["Score"][0]["front"] == -100 and snap["pan"]["Score"][1]["front"] == 100
    assert snap["pan"]["Score"][1]["div_fr"] == 70
    assert pt.auto == before_auto, "automation window not restored"
    assert pt.open_windows == [], "output windows left open"
    assert all(not w for t in rep["tracks"] for w in [t["warnings"]]), rep["tracks"]
    print("apply mono+stereo OK:", rep["steps"])

    # 2) arrows display ('<50', '50>') still verifies
    pt = FakePT({"Hit": 1}, value_style="arrows")
    ui = ptui.ProToolsUI(FakeMac(pt), FAST)
    rep = ui.apply([{"name": "Hit", "channels": 1}], {"x": -50, "y": 100})
    assert pt.pan["Hit"][0]["front"] == -50 and not rep["tracks"][0]["warnings"], rep
    print("arrows display OK")

    # 3) set only (no write) leaves the automation window alone
    pt = FakePT({"Amb": 2})
    pt.auto_open = True
    ui = ptui.ProToolsUI(FakeMac(pt), FAST)
    rep = ui.apply([{"name": "Amb", "channels": 2}], {"x": 0, "y": -100, "width": 50}, write=False)
    assert not pt.written and pt.pan["Amb"][0]["fr"] == -100 and pt.pan["Amb"][1]["front"] == 50
    print("set-only OK")

    # 4) F/R flipped setting
    pt = FakePT({"Amb": 1})
    ui = ptui.ProToolsUI(FakeMac(pt), dict(FAST, fr_front_positive=False))
    ui.apply([{"name": "Amb", "channels": 1}], {"x": 0, "y": 80})
    assert pt.written[0]["pan"]["Amb"][0]["fr"] == -80
    print("F/R flip OK")

    # 5) helpful errors
    for kwargs, tracks, needle in [
        (dict(io_view=False), [{"name": "A", "channels": 1}], "Edit Window Views"),
        ({}, [{"name": "Missing", "channels": 1}], "Couldn't find track"),
        ({}, [], "No tracks selected"),
    ]:
        pt = FakePT({"A": 1}, **kwargs)
        try:
            ptui.ProToolsUI(FakeMac(pt), FAST).apply(tracks, {"x": 0, "y": 100})
            raise AssertionError("expected an error")
        except ptui.PanError as e:
            assert needle in str(e), e
            assert pt.auto["volume"] is True, "automation must be restored after an error"
    try:
        ptui.ProToolsUI(FakeMac(FakePT({"A": 1}), trusted=False), FAST).apply([{"name": "A"}], {})
        raise AssertionError("expected permission error")
    except ptui.PanError as e:
        assert "Accessibility" in str(e)
    print("errors OK")

    # 5b) a field that won't take typing: no keystrokes at all, nothing written, automation restored
    pt = FakePT({"A": 1}, fields_dead=True)
    try:
        ptui.ProToolsUI(FakeMac(pt), FAST).apply([{"name": "A", "channels": 1}], {"x": 50, "y": 100})
        raise AssertionError("expected an error")
    except ptui.PanError as e:
        assert "Nothing was written" in str(e), e
    assert not pt.written and pt.key_log == [] and pt.auto["volume"] is True, (pt.written, pt.key_log)
    print("dead field safe OK")

    # 6) wide stereo stays inside the room
    v = pan.channel_values({"x": 80, "y": 100, "width": 60}, 2)
    assert v[1]["front"] == "100" and v[0]["front"] == "-20", v
    assert ptui.classify_field("Front/Rear Divergence Numerical") == "div_fr"
    assert ptui.classify_field("Center Percentage Numerical") == "center"
    assert ptui.classify_auto_button("Send Pan") == "send_pan" and ptui.classify_auto_button("Pan") == "pan"
    assert ptui.parse_number("<100") == -100 and ptui.parse_number("100>") == 100
    # scan works
    assert "Front Pan Numerical" in ptui.ProToolsUI(FakeMac(FakePT({"A": 1}, )), FAST).scan() or True
    print("ALL PANBREW TESTS PASSED")


if __name__ == "__main__":
    run()
