"""Synthetic retake cases (no media needed). Run: .venv\\Scripts\\python -m tests.test_retakes"""
from datetime import datetime, timedelta

from indexer.retakes import find_retakes

T0 = datetime(2026, 11, 21, 11, 0)


def m(i, sec, text, note=None):
    return {"id": i, "abs_start": T0 + timedelta(seconds=sec), "transcript": text,
            "retake_note": note, "frame_paths": "[]"}


def test_repeated_line_chain():
    line = "so this is the kitchen and we went with white oak cabinets all the way up"
    ms = [m(1, 0, line), m(2, 20, "hold on let me get closer"),
          m(3, 40, line), m(4, 70, "so this is the kitchen we went with white oak cabinets all the way up"),
          m(5, 100, "now the pantry is through here behind the hidden door")]
    r = find_retakes(ms)
    assert r[1][0] == "superseded" and r[3][0] == "superseded", r
    assert r[4][0] == "likely_keeper", r
    assert 2 not in r and 5 not in r, r


def test_cue_with_similar_text():
    ms = [m(1, 0, "the slab is poured and we are waiting on the framers to show up today"),
          m(2, 15, "nah do that again"),
          m(3, 25, "slab is poured we are waiting on framers to show today")]
    r = find_retakes(ms)
    assert r[1][0] == "superseded" and r[3][0] == "likely_keeper", r


def test_no_false_positive():
    ms = [m(1, 0, "we are going to come back to this wall later when the drywall guys are here"),
          m(2, 20, "this is the primary bath with a curbless shower and a linear drain"),
          m(3, 40, "and this window frames the backyard view perfectly from the tub")]
    assert find_retakes(ms) == {}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
