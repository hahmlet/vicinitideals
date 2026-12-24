"""A busy street line long enough to hold a drive wherever the neighbours'
drives are (FOLLOWUPS 368, lane spacing-long-line-368).

A code that keeps ``S`` feet between driveways on a busy street bars every
frontage on one here (``frontage`` in ``flats/config/driveway_spacing.yaml``),
because no map holds the neighbours' driveways. But a neighbour's driveway
leaves the neighbour's own lot, so on the lot's side of the street it lies past
one end or the other of the lot's own street line. A drive standing ``S`` feet
in from both ends keeps the figure from every one of them, whatever they are.

It is taken only where (:func:`proved`):

* the city's text measures between driveways **on the same side of the
  street** (the entry's ``own_line``, quoted). A code that counts driveways
  across the street, or does not say, is left barred: a drive across the road
  is not past the end of the line;
* the line is **one straight run** of lot line (:func:`straight_run`): never a
  corner lot's two streets added together, nor a line round a bend;
* each driveway is measured between the tops of its approach wings, which the
  plan does not draw, so a wing of the lot's own and one of the neighbour's
  that laps the lot line are added at each end (``wing_ft``);
* the drive keeps its distance from every street corner too: the entry's
  ``from_intersections`` for that class, read as on any other street. Where
  the code keeps a busy street's drives beyond a corner's waiting cars, whose
  length nothing measures, a street meeting from across counts as well;
* no other street of the lot is of a lower class or unread, since each of
  these codes takes the drive from the street of the lowest class first. One
  frontage bent onto a second street reads as its busiest, so the rest of its
  own line is asked too, line by line (22E16C 03001 Gladstone: 193 ft of its
  Cason Road line runs on along Rivergate School Road, a local street).

What comes back is the run and the distances a drive on it keeps, so
:func:`flats.geom.driveway_spacing.span_clear` holds the drive as drawn to the
middle stretch, as it holds one near a corner. A county road, a state highway
and the street a corner lot's drive may use are asked after, as before.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, NamedTuple

from flats.geom.durham_apron import _best_clearance_with_allowances
from flats.geom.edges import bearing_delta, bearing_deg

if TYPE_CHECKING:
    from flats.geom.driveway_spacing import SpacingRules

#: A piece of the run may turn this far off the line between the run's ends:
#: drafting, not a bend. Not a code figure.
STRAIGHT_DEG = 5.0
#: Two pieces join within this, feet: lot lines meet where they are drawn to.
JOIN_FT = 0.5
#: A piece shorter than this has no direction worth reading.
SHORT_FT = 2.0


@dataclasses.dataclass(frozen=True)
class OwnFigure:
    """The distance between driveways a proof on one class of street keeps:
    the largest the city prints for it."""

    figure_ft: float
    cite: str
    quote: str


@dataclasses.dataclass(frozen=True)
class OwnLine:
    """An entry's ``own_line``: the city measures between driveways on the
    same side of the street (``quote`` prints ``words``)."""

    #: The entry's class words, the lowest class first.
    order: tuple[str, ...]
    figures: Mapping[str, OwnFigure]
    #: One approach wing, as the city's standard drawing draws its widest.
    wing_ft: float
    wing_cite: str
    wing_quote: str
    cite: str
    quote: str
    words: str
    ruling: str

    def quotes(self) -> list[tuple[str, float | None, str]]:
        return [
            (self.quote, None, self.cite),
            (self.wing_quote, None, self.wing_cite),
            *((f.quote, f.figure_ft, f.cite) for f in self.figures.values()),
        ]


def parse(layer: str, raw: Mapping[str, Any] | None, rules: Any) -> OwnLine | None:
    """An entry's ``own_line`` block; ``rules`` its intersection rules. Each
    class it opens must be spaced from street corners as well."""
    if not raw:
        return None
    figures = {
        str(k): OwnFigure(float(v["figure_ft"]), str(v["cite"]), str(v["quote"])) for k, v in raw["figures"].items()
    }
    out = OwnLine(
        tuple(str(v) for v in raw["order"]), figures, float(raw["wing_ft"]), str(raw["wing_cite"]),
        str(raw["wing_quote"]), str(raw["cite"]), str(raw["quote"]), str(raw["words"]), str(raw["ruling"]),
    )
    for cls in figures:
        if cls not in out.order:
            raise ValueError(f"{layer}: own_line class {cls!r} is not in its order")
        crossed = set().union(*(r.cross for r in rules if cls in r.on))
        if not set(out.order) <= crossed:
            raise ValueError(f"{layer}: own_line class {cls!r} is not spaced from every class of street corner")
    return out


def straight_run(chain: Sequence[Any]) -> tuple[Any, ...]:
    """The longest straight, unbroken run of ``chain``'s lines."""
    best: tuple[float, tuple[Any, ...]] = (0.0, ())
    for i in range(len(chain)):
        for j in range(i, len(chain)):
            if j > i and math.dist((chain[j - 1].x2, chain[j - 1].y2), (chain[j].x1, chain[j].y1)) > JOIN_FT:
                break
            run = chain[i : j + 1]
            a, b = (run[0].x1, run[0].y1), (run[-1].x2, run[-1].y2)
            long = math.dist(a, b)
            if long <= best[0]:
                continue
            along = bearing_deg(*a, *b)
            if all(e.length_ft < SHORT_FT or bearing_delta(e.bearing_deg, along) <= STRAIGHT_DEG for e in run):
                best = (long, tuple(run))
    return best[1]


class Proof(NamedTuple):
    """One straight run of a barred frontage a drive stands on lawfully
    wherever the neighbours' drives are: its lines, the ``(station, feet)``
    distances a drive on it keeps, and the account."""

    run: tuple[Any, ...]
    needs: list[tuple[Any, ...]]
    said: str


def lowest(cls: str | None, classes: Sequence[str | None], order: Sequence[str]) -> bool:
    """Whether a frontage of class ``cls`` is on the lot's street of the
    lowest class, every street's class read."""
    if cls not in order or any(c not in order for c in classes):
        return False
    return order.index(cls) == min(order.index(c) for c in classes)  # type: ignore[arg-type]


def one_line(
    chain: Sequence[Any],
    whole: Sequence[Any],
    cls: str,
    classes: Sequence[str | None],
    order: Sequence[str],
    line_class: Callable[[Any], str | None],
) -> tuple[Any, ...] | None:
    """The straight run of a frontage of class ``cls`` a drive may be proved
    on, or None: the lot's street of the lowest class, the rest of its own
    line (``whole``) asked too (module docstring)."""
    from flats.geom.driveway_spacing import MIN_READ_EDGE_FT, corner_pieces

    if not lowest(cls, classes, order):
        return None
    run = straight_run(chain)
    corner = corner_pieces(whole)
    rest = [
        e for k, e in enumerate(whole) if e not in run and k not in corner and e.length_ft >= MIN_READ_EDGE_FT
    ]
    if rest and not lowest(cls, [cls, *(line_class(e) for e in rest)], order):
        return None
    return run


def off_corners(
    run: Sequence[Any],
    cls: str,
    rules: "SpacingRules",
    read: Callable[[Sequence[Any], "SpacingRules", list[tuple[Any, ...]]], tuple[str, str]],
) -> tuple[list[tuple[Any, ...]], str] | None:
    """The distances a drive on ``run`` keeps from the street corners by the
    entry's rules with ``cls`` not barred, and the account; None where they
    leave no spot, or are not read."""
    from flats.geom.driveway_spacing import CLEAR

    queue = any(cls in r.on and r.unread_cross for r in rules.intersections)
    opened = dataclasses.replace(
        rules,
        frontage={k: v for k, v in rules.frontage.items() if k != cls},
        across_t=None if queue else rules.across_t,
        t_intersection=None,
    )
    needs: list[tuple[Any, ...]] = []
    got, said = read(run, opened, needs)
    return (needs, said) if got == CLEAR else None


def has_room(long: float, needs: Sequence[tuple[Any, ...]]) -> bool:
    """Whether some spot on a run ``long`` feet keeps every distance."""
    from flats.geom.driveway_spacing import PASS_APRON_FT, PASS_INSET_FT

    room = _best_clearance_with_allowances(long, [(n[0], n[1]) for n in needs], PASS_APRON_FT, inset=PASS_INSET_FT)
    return room >= 0.0


def proved(
    chain: Sequence[Any],
    whole: Sequence[Any],
    cls: str,
    classes: Sequence[str | None],
    rules: "SpacingRules",
    line_class: Callable[[Any], str | None],
    read: Callable[[Sequence[Any], "SpacingRules", list[tuple[Any, ...]]], tuple[str, str]],
) -> Proof | None:
    """The proof for one barred frontage of class ``cls`` (module docstring),
    or None. ``whole`` is the frontage before any part past its street was cut
    off; ``classes`` are every frontage's; ``line_class`` reads the street
    one line of this one is on; ``read`` reads a frontage's
    street corners by the rules it is given, filling the distances kept
    (:func:`flats.geom.driveway_spacing._chain_reading`)."""
    from flats.geom.driveway_spacing import PASS_APRON_FT

    own = rules.own_line
    if own is None or cls not in own.figures:
        return None
    run = one_line(chain, whole, cls, classes, own.order, line_class)
    if run is None:
        return None
    long = sum(e.length_ft for e in run)
    figure = own.figures[cls].figure_ft
    keep = figure + 2.0 * own.wing_ft
    if long < 2.0 * keep + PASS_APRON_FT:
        return None
    kept = off_corners(run, cls, rules, read)
    if kept is None:
        return None
    needs, said = kept
    needs += [(0.0, keep), (long, keep)]
    if not has_room(long, needs):
        return None
    return Proof(run, needs, (
        f"{said}; {long:.0f} ft of one straight street line, a drive {keep:.0f} ft in from both ends keeps "
        f"{figure:g} ft from any neighbour's drive on this side of the street ({own.ruling})"
    ))


__all__ = [
    "OwnFigure", "OwnLine", "Proof", "has_room", "lowest", "off_corners", "one_line", "parse", "proved",
    "straight_run",
]
