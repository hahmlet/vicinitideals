"""The slab set lower into a slope (FOLLOWUPS 528; Steph 2026-12-24).

Today's slab stands 8 in above the highest ground under the building. Lowered,
the ground at the building is dug to ``lower_in`` below that high point -- the
**dug level** -- and the slab stands the same 8 in above it, so every downhill
door is ``lower_in`` nearer the ground. The dig runs 5 ft out from the building
(``lower_out_ft``); a low wall there holds the uphill ground back; a door that
faces it opens onto a landing and steps **up** to the ground beyond.

Only the slab (method A): the raised floor stands 33 in up, so lowering it 24 in
brings it no lower than today's slab.

* :data:`ACTIVE` / :func:`to` -- how far down the screen stands the building in
  this reading: 0 everywhere unless the lower-floor pass asks
  (:mod:`flats.ingest.lower_floor`), so nothing changes for any other lot.
* :class:`Dug` -- the finished ground: the natural ground, cut to the dug level.
  Every downhill measure (drops, doors, fill) is taken on it.
* :func:`describe` -- the dig, the wall and the uphill doors, off the natural
  ground (:class:`Lowered`, stored on the measured record).
* :func:`wall_line` -- the wall's own line, station by station, for the
  drawing's checks.

Every figure is in flats/config/foundation.yaml (``lowered``), a guess Steph
took as one (2026-12-24, "I'm good with our guesses on everything").
"""

from __future__ import annotations

import contextlib
import json
import math
from collections.abc import Iterator, Mapping
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from typing import Any

from flats.foundation.ground import Ground
from flats.foundation.settings import Settings

#: Inches the slab is set lower in this reading.
ACTIVE: ContextVar[float] = ContextVar("lower_floor_in", default=0.0)


@contextlib.contextmanager
def to(lower_in: float) -> Iterator[None]:
    """Read every building's slab ``lower_in`` lower while this is open."""
    token = ACTIVE.set(float(lower_in))
    try:
        yield
    finally:
        ACTIVE.reset(token)


@dataclass(frozen=True)
class Dug(Ground):
    """The finished ground: ``natural`` cut to ``level`` (ft)."""

    natural: Ground
    level: float

    @property
    def lump_ft(self) -> float:  # type: ignore[override]
        return 0.0

    @property
    def cell_m(self) -> float | None:  # type: ignore[override]
        return self.natural.cell_m

    @property
    def source(self) -> str:  # type: ignore[override]
        return self.natural.source

    def __call__(self, x: float, y: float) -> float:
        return min(self.natural(x, y), self.level)


@dataclass(frozen=True, slots=True)
class UpDoor:
    """A door facing dug ground: the landing, and the steps up from it."""

    face: str
    x_ft: float
    #: The ground at the top of the steps, above the dug level (in).
    rise_in: float
    risers: int
    #: How far out from the building the steps end (in).
    run_in: float


@dataclass(frozen=True, slots=True)
class Lowered:
    """What setting the slab ``lower_in`` lower takes on one lot."""

    lower_in: float
    #: The natural high point under the building (ft, the ground's datum).
    natural_high_z: float
    #: Ground dug away between the natural ground and the dug level (cu yd).
    dig_yd3: float
    #: The wall: its length, the most and the mean ground it holds back, and
    #: the face that holds it (sq ft).
    wall_ft: float
    wall_max_in: float
    wall_mean_in: float
    wall_sf: float
    doors: tuple[UpDoor, ...]

    @property
    def level_z(self) -> float:
        return self.natural_high_z - self.lower_in / 12.0

    def text(self) -> str:
        """The record's column: JSON."""
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def of(cls, raw: Any) -> Lowered | None:
        """Back from :meth:`text`; None where the record holds none."""
        if not isinstance(raw, (str, Mapping)) or not raw:
            return None
        got = dict(json.loads(raw) if isinstance(raw, str) else raw)
        return cls(**{**got, "doors": tuple(UpDoor(**d) for d in got["doors"])})


@dataclass(frozen=True, slots=True)
class Station:
    """One foot or so of the wall's line."""

    #: "front", "back", "left end" or "right end".
    side: str
    #: The nearest point of the building, and the wall's outer face (model ft).
    base: tuple[float, float]
    out: tuple[float, float]
    length_ft: float
    #: The ground it holds back (in); 0 where the ground is at or below the
    #: dug level and there is no wall.
    held_in: float


def wall_line(ground: Ground, level: float, s: Settings) -> list[Station]:
    """The line ``lower_out_ft`` out from the building all round, rounded at the
    corners, with the natural ground each station stands above the dug level."""
    out, long, wide = s.lower_out_ft, s.length_ft, s.width_ft
    raw: list[tuple[str, tuple[float, float], tuple[float, float], float]] = []

    def straight(side: str, n_ft: float, at: Any) -> None:
        n = max(1, round(n_ft / s.station_ft))
        for i in range(n):
            base, far = at((i + 0.5) * n_ft / n)
            raw.append((side, base, far, n_ft / n))

    straight("front", long, lambda u: ((u, 0.0), (u, -out)))
    straight("back", long, lambda u: ((u, wide), (u, wide + out)))
    straight("left end", wide, lambda u: ((0.0, u), (-out, u)))
    straight("right end", wide, lambda u: ((long, u), (long + out, u)))
    arc = out * math.pi / 2
    n = max(2, round(arc / s.station_ft))
    for x, y, start in ((0.0, 0.0, 180), (long, 0.0, 270), (long, wide, 0), (0.0, wide, 90)):
        for i in range(n):
            a = math.radians(start + (i + 0.5) * 90 / n)
            dx, dy = math.cos(a), math.sin(a)
            side = (("left end" if dx < 0 else "right end") if abs(dx) > abs(dy) else ("front" if dy < 0 else "back"))
            raw.append((side, (x, y), (x + out * dx, y + out * dy), arc / n))
    stations = []
    for side, base, far, length in raw:
        held = (ground(*far) - level) * 12.0
        stations.append(Station(side, base, far, length, held if held > s.lower_wall_min_in + s.tolerance_in else 0.0))
    return stations


def up_door(ground: Ground, level: float, face: str, x: float, y: float, s: Settings) -> UpDoor | None:
    """The steps up from one door's landing, or None where the ground beyond the
    dig is no higher than the dug level. The landing is dug to the wall, so the
    steps end there or, where they run farther, where they end."""
    from flats.foundation.measure import door_out

    ox, oy = door_out(face)
    out_in = s.lower_out_ft * 12.0

    def rise(run_in: float) -> float:
        return (ground(x + ox * run_in / 12.0, y + oy * run_in / 12.0) - level) * 12.0

    if rise(out_in) <= s.lower_wall_min_in + s.tolerance_in:
        return None
    k = 0
    while True:
        k += 1
        run = max(out_in, s.lower_landing_in + s.tread_in * (k - 1))
        up = rise(run)
        # One past the cap is over it: no need to look farther up the slope.
        if up <= k * s.riser_in + s.tolerance_in or k > s.cap_risers:
            return UpDoor(face, x, up, k, run)


def describe(ground: Ground, high_z: float, lower_in: float, s: Settings) -> Lowered:
    """The dig, the wall and the uphill doors on the natural ``ground``, whose
    high point under the building is ``high_z``."""
    from flats.foundation.measure import door_points

    level = high_z - lower_in / 12.0
    out, step = s.lower_out_ft, s.fill_cell_ft
    nx = max(1, round((s.length_ft + 2 * out) / step))
    ny = max(1, round((s.width_ft + 2 * out) / step))
    dx, dy = (s.length_ft + 2 * out) / nx, (s.width_ft + 2 * out) / ny
    dug = 0.0
    for i in range(nx):
        x = -out + (i + 0.5) * dx
        off_x = max(-x, x - s.length_ft, 0.0)
        for j in range(ny):
            y = -out + (j + 0.5) * dy
            off_y = max(-y, y - s.width_ft, 0.0)
            if off_x * off_x + off_y * off_y <= out * out:
                dug += max(0.0, ground(x, y) - level) * dx * dy
    held = [st for st in wall_line(ground, level, s) if st.held_in > 0]
    length = sum(st.length_ft for st in held)
    face = sum(st.length_ft * st.held_in / 12.0 for st in held)
    doors = [up_door(ground, level, f, x, y, s) for f, x, y in door_points(s)]
    return Lowered(
        lower_in=float(lower_in), natural_high_z=high_z, dig_yd3=dug / 27.0, wall_ft=length,
        wall_max_in=max((st.held_in for st in held), default=0.0),
        wall_mean_in=face * 12.0 / length if length else 0.0, wall_sf=face,
        doors=tuple(d for d in doors if d is not None),
    )


@dataclass(frozen=True, slots=True)
class Works:
    """What the lowered floor adds to build, before prices."""

    haul_yd3: float
    concrete_yd3: float
    bars_lb: float
    form_sf: float


def footing_w_ft(low: Lowered, s: Settings) -> float:
    return max(s.lower_footing_w_ft, s.lower_footing_share * low.wall_max_in / 12.0)


def works(low: Lowered, s: Settings) -> Works:
    """The dig (loosened, with the wall's own trench) and the wall: a plain
    stem on a strip footing, its underside ``lower_embed_in`` below the dug
    level."""
    footing = footing_w_ft(low, s)
    stem_below = (s.lower_embed_in - s.lower_footing_t_in) / 12.0
    stem_sf = low.wall_sf + low.wall_ft * stem_below
    concrete = (stem_sf * s.lower_wall_t_in / 12.0 + low.wall_ft * footing * s.lower_footing_t_in / 12.0) / 27.0
    trench = low.wall_ft * footing * s.lower_embed_in / 12.0 / 27.0
    return Works(
        haul_yd3=(low.dig_yd3 + trench) * s.lower_swell,
        concrete_yd3=concrete * s.concrete_waste,
        bars_lb=concrete * s.lower_bar_lb_per_yd3,
        form_sf=2.0 * stem_sf,
    )


__all__ = ["ACTIVE", "Dug", "Lowered", "Station", "UpDoor", "Works", "describe", "footing_w_ft", "to", "up_door",
           "wall_line", "works"]
