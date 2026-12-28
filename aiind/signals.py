"""Early-warning rule for noisy daily price series.

Momentum on a day is the trailing 7-day mean against the same mean 14 days
earlier. A signal switches on when momentum passes +-THRESHOLD on CONFIRM
consecutive observations and switches off once it is back inside +-THRESHOLD/2,
so one odd day neither raises nor clears it. States and the event log are
recomputed from the series on every build: nothing is stored.

The parameters were picked on 51 days of Ornn data (Nov-Dec 2026), i.e. in
sample. Re-check them once there are a few more months of history.
"""
from __future__ import annotations

from datetime import date, timedelta

Pt = tuple[str, float]  # (iso date, value)

WINDOW = 7
MIN_OBS = 4  # observations a 7-day window needs; collection skips a day now and then
LAG = 14
THRESHOLD = 5.0
CONFIRM = 2
BROAD = 2  # this many GPUs moving the same way is a market signal
STALE_DAYS = 3


def smooth(pts: list[Pt], window: int = WINDOW, min_obs: int = MIN_OBS) -> list[Pt]:
    """Trailing mean over calendar days, so gaps do not stretch the window."""
    out = []
    for d, _ in pts:
        lo = (date.fromisoformat(d) - timedelta(days=window - 1)).isoformat()
        chunk = [v for x, v in pts if lo <= x <= d]
        if len(chunk) >= min_obs:
            out.append((d, sum(chunk) / len(chunk)))
    return out


def change(pts: list[Pt], lag: int = LAG) -> list[Pt]:
    """Percent change of the 7-day mean against `lag` days earlier."""
    sm = smooth(pts)
    out = []
    for d, v in sm:
        target = date.fromisoformat(d) - timedelta(days=lag)
        # A missed collection day leaves no mean for the exact date: take the closest one up to 2 days older.
        lo, hi = (target - timedelta(days=2)).isoformat(), target.isoformat()
        base = [b for x, b in sm if lo <= x <= hi]
        if base and base[-1]:
            out.append((d, (v / base[-1] - 1) * 100))
    return out


def states(pts: list[Pt]) -> list[tuple[str, int, float]]:
    """(date, state, momentum) per day; state is -1 falling, 0 quiet, 1 rising."""
    state = pending = streak = 0
    out = []
    for d, m in change(pts):
        if m >= THRESHOLD:
            want = 1
        elif m <= -THRESHOLD:
            want = -1
        elif state and m * state > THRESHOLD / 2:
            want = state
        else:
            want = 0
        streak = streak + 1 if want == pending else 1
        pending = want
        if want != state and streak >= CONFIRM:
            state = want
        out.append((d, state, m))
    return out


def events(name: str, pts: list[Pt]) -> list[dict]:
    out, prev = [], 0
    for d, s, m in states(pts):
        if s != prev:
            out.append({"date": d, "name": name, "state": s, "change": m})
            prev = s
    return out


def last_change(pts: list[Pt], lag: int) -> float | None:
    ch = change(pts, lag)
    return ch[-1][1] if ch and ch[-1][0] == pts[-1][0] else None


def summary(name: str, pts: list[Pt], today: date) -> dict | None:
    """One row of the signals table. `state` is None while history is too short."""
    if not pts:
        return None
    sm, st = smooth(pts), states(pts)
    since = None
    if st and st[-1][1]:
        since = events(name, pts)[-1]["date"]
    return {
        "name": name,
        "date": pts[-1][0],
        "price": sm[-1][1] if sm else pts[-1][1],
        "last": pts[-1][1],
        "d7": last_change(pts, 7),
        "d14": last_change(pts, 14),
        "d30": last_change(pts, 30),
        "state": st[-1][1] if st else None,
        "since": since,
        "stale": (today - date.fromisoformat(pts[-1][0])).days > STALE_DAYS,
    }


def broad_events(series: dict[str, list[Pt]]) -> list[dict]:
    """Days when the number of GPUs moving the same way crosses BROAD."""
    by_day: dict[str, dict[str, int]] = {}
    for name, pts in series.items():
        for d, s, _ in states(pts):
            by_day.setdefault(d, {})[name] = s
    out, prev = [], 0
    for d in sorted(by_day):
        down = [n for n, s in by_day[d].items() if s < 0]
        up = [n for n, s in by_day[d].items() if s > 0]
        cur = -1 if len(down) >= BROAD and len(down) > len(up) else 1 if len(up) >= BROAD and len(up) > len(down) else 0
        if cur != prev:
            out.append({"date": d, "state": cur, "names": down if cur < 0 else up if cur > 0 else []})
            prev = cur
    return out
