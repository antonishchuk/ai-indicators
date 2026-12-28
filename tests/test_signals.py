from datetime import date, timedelta

import pytest

from aiind import signals
from aiind.local_silicondata import parse_page

START = date(2026, 1, 1)


def series(values):
    return [((START + timedelta(days=i)).isoformat(), v) for i, v in enumerate(values) if v is not None]


def test_flat_and_single_outlier_stay_quiet():
    vals = [10.0] * 60
    vals[40] = 7.5  # the one-day dip that faked +16% on the old tile
    assert signals.events("x", series(vals)) == []


@pytest.mark.parametrize("step,state", [(-0.01, -1), (0.01, 1)])
def test_steady_trend_fires_in_the_right_direction(step, state):
    vals = [10.0] * 30 + [10.0 * (1 + step * i) for i in range(1, 21)]
    ev = signals.events("x", series(vals))
    assert [e["state"] for e in ev] == [state]
    assert ev[0]["date"] < (START + timedelta(days=45)).isoformat()


def test_signal_clears_after_the_move_ends():
    ev = signals.events("x", series([10.0] * 30 + [8.0] * 40))
    assert [e["state"] for e in ev] == [-1, 0]


def test_gaps_do_not_break_the_comparison():
    vals = [10.0] * 30 + [8.0] * 14
    vals[26] = vals[29] = None
    assert signals.states(series(vals))[-1][1] == -1


def test_short_history_has_no_state():
    row = signals.summary("B300", series([9.65]), START)
    assert row["state"] is None and row["d14"] is None and row["price"] == 9.65


def test_broad_needs_two_gpus():
    fall, flat = series([10.0] * 30 + [8.0] * 10), series([10.0] * 40)
    assert signals.broad_events({"a": fall, "b": flat}) == []
    ev = signals.broad_events({"a": fall, "b": fall, "c": flat})
    assert ev[0]["state"] == -1 and ev[0]["names"] == ["a", "b"]


def test_silicondata_table():
    html = '<tr><th scope="row">Dec 1, 2026</th><td>3.10</td></tr><tr><th scope="row">Nov 30, 2026</th><td>3.<!-- -->04</td></tr>'
    assert parse_page(html) == [("2026-11-30", 3.04), ("2026-12-01", 3.10)]
