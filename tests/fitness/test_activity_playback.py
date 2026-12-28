"""Recording served to the flyover of the Overview map: aligned lists, stops left out, nothing without a usable stream."""

import json
from types import SimpleNamespace

from app.fitness.activity_playback import MAX_SAMPLES, activity_playback


def play(time=None, distance=None, altitude=None, heartrate=None):
    def text(values):
        return json.dumps(values) if values is not None else None

    row = SimpleNamespace(time_json=text(time), distance_json=text(distance), altitude_json=text(altitude), heartrate_json=text(heartrate))
    return activity_playback(SimpleNamespace(get=lambda model, id_: row), 1)


def test_stops_are_left_out():
    """A minute at a red light does not count in the time played; a distance that goes back is a stop too."""
    out = play([0, 10, 70, 80, 90], [0, 30, 31, 61, 60], altitude=[5, 6, 6, 7, 7])
    assert out["time_s"] == [0, 10, 10, 20, 20]
    assert out["distance_m"] == [0, 30, 31, 61, 61]
    assert out["altitude_m"] == [5, 6, 6, 7, 7]


def test_long_activity_is_thinned_out():
    """An ultra recorded each second: few samples, the last one kept."""
    out = play(list(range(100_000)), [i * 2 for i in range(100_000)], heartrate=[120] * 100_000)
    assert len(out["time_s"]) == len(out["heartrate"]) <= MAX_SAMPLES + 1
    assert (out["time_s"][-1], out["distance_m"][-1]) == (99_999, 199_998)


def test_no_usable_recording():
    """Nothing stored, a stream without distance, or no movement: None. Lists of another length are not served."""
    assert activity_playback(SimpleNamespace(get=lambda model, id_: None), 1) is None
    assert play([0, 1]) is play([0, 1], [0, 0]) is None
    assert play([0, 10], [0, 30], altitude=[1])["altitude_m"] is None
