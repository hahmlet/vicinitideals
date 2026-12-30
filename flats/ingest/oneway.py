"""Which rule edits can only tighten the screen, so a lot already RED has nothing to gain from them.

The scope tool (:mod:`flats.ingest.reach`) maps a changed rule to every lot of
its place or zone. Where the edit can only make the answer worse, a lot RED on
something the edit cannot touch stays RED, and screening it again buys nothing: rel28's five silent-code
places reached 163,647 lots, of which 22,067 could move (FOLLOWUPS 330). This
says which edits those are. Nothing here screens a lot.

**The direction is declared, from what the screen does with the field**
(:data:`GROUPS`), never guessed from its name or from a number going down. An
undeclared field counts as both ways. A group is the fields one reading of the
code takes together, the functions that read them, and :attr:`Group.tightens`,
which compares what the group comes to in one zone before and after.

**An edit is one-way for a zone** when all of these hold; otherwise every lot
is reached, as before:

* everything else the zone resolves to is the same on both sides: every other
  value and field of its block, of the blocks it incorporates and of the layers
  above it (:func:`states`' ``rest``; reading ledgers aside). So an edit that
  tightens one field and touches a second, undeclared one is both ways, a
  change of citation text on an undeclared field included: a RED's row prints
  its citations;
* the group's values are the same, or each value stated before and after is
  plain (no variant, band, gate, exemption, preemption or footnote cap): a
  variant's answer depends on the lot;
* the zone's rules bind as before: signed on both sides, or unsigned on both.
  The colour reads every value as if signed, but an unsigned value in a signed
  zone takes its as-signed answer away, which some searches start from;
* the group tightens.

**A RED is left out only for a miss the edit cannot reach** (:attr:`Group.fixed`,
:func:`reds`): one of its binds must be a check of the lot or the fit that holds
wherever the plan stands. A hold can move a plan. Every search that stands one
elsewhere refuses a spot only where the drawing in hand was clear and the spot is
not, so a rule that newly holds the drawing in hand lets it take a spot it would
have refused; and a newly held court is turned to another angle first
(``court_turned``). Either can bring a plan RED on its hose or its steps to one
that is not, so those REDs are always in (read again 2026-12-23, FOLLOWUPS 330b).
A row shows the binds of the one form or reading kept; a few lots whose other form
misses only on its spot are not told apart (8 of 64,489 in the rel28 example).

**A place-wide edit** must be one-way in every zone of the place and of the
places under it. A zone's own values outrank a place's default, and a default
can loosen it: ``street: front`` put above a zone whose own rule held EVERY
street line narrows that zone's rule to the front. One such zone and the whole
place is both ways. A place that names the changed one is one-way only where it
names it as the code a pocket's lots are read under (``zone_rulings.*.of``).

**The code can move under a declaration.** :func:`lapsed` lists the functions
that read a group's fields in the commit being screened; one the declaration
does not list, or one gone, and the group counts as both ways until somebody
reads the code again and updates :attr:`Group.readers`.

**Not one-way, though the name says so** (read 2026-12-23):

* ``parking_front_prohibited``: turned on, it switches the ``front`` reading of
  ``parking_behind_building_lines`` off and moves the court to other windows;
* ``setback_front_max_streets`` to a ``_settled`` reading: a front maximum that
  now fails unproven holds a RED on fire access or the steps as a question
  (:mod:`flats.ingest.front_max_place`, FOLLOWUPS 323);
* setbacks: the lot's width is measured at the setback line, and a deeper front
  yard can widen it;
* ``min_lot_sqft``: missing it can switch a lot-of-record relief on;
* ``quadplex_allowed`` to false: a conditional-use path in the relief policy
  makes it a question, and the townhouse form may then not be asked.

A RED left out keeps its old row, so its page names the reasons it was RED for
and not the new one, like a sleeping lot's, until it is next screened.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

#: A field no value states.
ABSENT = "<absent>"


@dataclass(frozen=True)
class Group:
    """Fields one reading of the code takes together, and which way an edit to them goes."""

    name: str
    fields: tuple[str, ...]
    #: Every function that reads one of the fields (``path:function``), as read when declared.
    readers: frozenset[str]
    #: Whether going from one set of values to the other can only tighten, or changes nothing.
    tightens: Callable[[Mapping[str, Any], Mapping[str, Any]], bool]
    why: str
    #: The checks (``binds``) the group's fields cannot reach by any route, a plan stood elsewhere
    #: included: a lot RED on one of them stays RED. None named, and no RED is left out.
    fixed: frozenset[str] = frozenset()


def _court_held(values: Mapping[str, Any]) -> str:
    """Which street lines the parking court is kept behind (``court_behind_lines``)."""
    if values["parking_behind_building_lines"] is not True:
        return "none"
    street = values["parking_behind_building_lines_street"]
    return "every" if street in (None, ABSENT, "every") else str(street)


def _court_tightens(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    """From no line held to the front lines alone, and nothing else.

    ``every`` or a named street also moves the court to another window
    (``_drawn_how``), which can clear a lot its first window failed; ``front``
    never does. ``front`` allows a non-corner lot less overhang than ``every``
    (``_building_line_tol``), so neither of those two is stricter than the other."""
    was, now = _court_held(before), _court_held(after)
    return was == now or (was, now) == ("none", "front")


#: What the lot, its place, the building itself or the search of every position fails: the same
#: wherever the plan stands. Not here, because a drawing decides them or adds to them: the hose, the
#: steps, the front maximum, the drive, the court, the ground left over, coverage and frontage shares.
NO_SPOT_CLEARS = frozenset({
    "outside_ugb", "roll_red", "institutional_share", "use", "historic_listed", "public_sewer_service",
    "min_lot_area_sqft", "min_lot_width_ft", "min_average_lot_width_ft", "min_lot_depth_ft", "min_frontage_ft",
    "pod_footprint_area", "pod_width", "far", "min_far", "density_du_per_acre",
    "roof_pitch", "min_height_ft", "min_stories", "min_ground_story_ft",
    "fit_ft", "steep_ground",
})

GROUPS: tuple[Group, ...] = (
    Group(
        name="parking_behind_building_lines",
        fields=("parking_behind_building_lines", "parking_behind_building_lines_street"),
        readers=frozenset({
            "ingest/quadfit.py:court_behind_lines",
            "ingest/quadfit.py:_building_line_tol",
            "ingest/quadfit.py:_drawn_how",
            # Reads whether the code is a silent one, to leave its full-width yard out when asked: with it
            # left out, the answer is the one the lot had with no line held.
            "ingest/quadfit.py:_court_in_front_yard",
            # Hands that to the hose's searches (hose_yard.Yard): which spots they refuse, so which spot a
            # plan is stood at. A plan RED there may be read again with the spots allowed (hose_passed_over).
            "ingest/quadfit.py:fire_checked",
            # Reads the street to leave a line held at the front alone out of the caps' loose search (577), so
            # that search answers "front" as it does "none". Its other searches read ``court_behind_lines``: a line
            # held only takes layouts away.
            "ingest/quadfit.py:_cap_streets",
        }),
        tightens=_court_tightens,
        why="holding the parking court behind the front building line only adds a hold and moves where a plan "
            "is stood; a RED on the lot, its use or its fit stays RED",
        fixed=NO_SPOT_CLEARS,
    ),
)


def declared_fields(groups: Iterable[Group] = GROUPS) -> dict[str, list[str]]:
    """Group name to its fields, as the probe takes them."""
    return {g.name: list(g.fields) for g in groups}


# --- the code the declarations rest on --------------------------------------------------


def readers(sources: Mapping[str, str], fields: Iterable[str]) -> set[str]:
    """Every function that names one of ``fields``, by its text or by a constant holding it."""
    fields = set(fields)
    trees = {rel: ast.parse(text) for rel, text in sources.items()
             if rel.endswith(".py") and not rel.startswith("tests/")}
    names: set[str] = set()
    for tree in trees.values():
        for node in tree.body:
            value = getattr(node, "value", None)
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(value, ast.Constant) and value.value in fields:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names |= {t.id for t in targets if isinstance(t, ast.Name)}
    out: set[str] = set()

    def walk(rel: str, node: ast.AST, unit: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = unit
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = f"{unit}.{child.name}" if unit else child.name
            named = (isinstance(child, ast.Constant) and isinstance(child.value, str) and child.value in fields
                     or isinstance(child, ast.Name) and child.id in names
                     or isinstance(child, ast.Attribute) and child.attr in names | fields)
            if named and unit:
                out.add(f"{rel}:{unit}")
            walk(rel, child, inner)

    for rel, tree in trees.items():
        # The rule loader and the encoding tools hold every field alike; the screen reads them.
        if not rel.startswith(("encode/", "provenance/", "watch/", "ingest/oneway.py")):
            walk(rel, tree, "")
    return out


def lapsed(sources: Mapping[str, str], groups: Iterable[Group] = GROUPS) -> dict[str, str]:
    """The groups whose fields the code at hand reads in other functions than the declaration lists, with which."""
    out: dict[str, str] = {}
    for g in groups:
        got = readers(sources, g.fields)
        if got != g.readers:
            new, gone = sorted(got - g.readers), sorted(g.readers - got)
            out[g.name] = "; ".join(p for p in (
                f"read by {', '.join(new)}, which the declaration does not list" if new else "",
                f"no longer read by {', '.join(gone)}" if gone else "") if p)
    return out


# --- what the probe says ----------------------------------------------------------------

#: Run by :data:`flats.ingest.reach.PROBE` once the rules are loaded: ``dump``, ``h``, ``out``,
#: ``layers`` and ``quadfit`` are its own. Per place, a hash of all but the declared fields
#: (``rest``) and which fields of a place name another; per zone, the same hash over everything
#: the zone resolves from, how its rules bind (``verdict``), and what each group comes to (``v``,
#: None where a value is not plain) with a hash of the raw values (``h``). ``fields`` hashes each undeclared field, to
#: name what changed.
PROBE = r'''
def one_way(groups, ledger):
    from flats.rules import caps
    from flats.rules.model import Value
    rules = quadfit._WORKER["rules"]
    declared = {f for fields in groups.values() for f in fields}
    TEXT = ("name", "value", "prov", "status", "reviewer", "reviewed")
    def rest_of(values):
        return {k: dump(v) for k, v in values.items() if k not in declared}
    def layer_rest(layer):
        body = {k: getattr(layer, k) for k in type(layer).model_fields if k not in ledger and k not in ("zones", "defaults")}
        return h([dump(body), rest_of(layer.defaults)])
    def block_rest(block):
        body = {k: getattr(block, k) for k in type(block).model_fields if k not in ledger and k != "values"}
        return h([dump(body), rest_of(block.values)])
    def plain(value, layer, where):
        bare = Value(**{k: getattr(value, k) for k in TEXT})
        return (value.value is not None and dump(bare) == dump(value)
                and not caps.caps_for(layer, where).get(value.name))
    rests = {lid: layer_rest(layer) for lid, layer in layers.items()}
    def state(stack):
        got = {}
        for group, fields in groups.items():
            raw, values = [], {}
            for layer, where, held in stack:
                for f in fields:
                    if f in held:
                        raw.append([layer, where, f, dump(held[f])])
                        if values is not None and plain(held[f], layer, where):
                            values[f] = held[f].value
                        else:
                            values = None
            got[group] = {"h": h(raw), "v": values}
        return got
    def names_in(x, path, found):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in layers:
                    found.setdefault(k, set()).add("%s.<key>" % path[0] if path else "<key>")
                names_in(v, path + (str(k),), found)
        elif isinstance(x, (list, tuple)):
            for v in x:
                names_in(v, path + ("[]",), found)
        elif isinstance(x, str) and x in layers:
            found.setdefault(x, set()).add("%s.*.%s" % (path[0], path[-1]) if len(path) > 2 else ".".join(path))
    for lid, layer in layers.items():
        chain = rules.chain_for(lid)
        above = [(c.layer, "(defaults)", c.defaults) for c in chain]
        base = [rests[c.layer] for c in chain]
        found = {}
        names_in(dump({k: getattr(layer, k) for k in type(layer).model_fields if k != "zones"}), (), found)
        own = lambda values: {k: h(dump(v)) for k, v in values.items() if k not in declared}
        zones = {"(defaults)": {"rest": h(base), "groups": state(above)}}
        for z in layer.zones:
            blocks, problem = rules.zone_chain(lid, z)
            zones[z] = {"rest": h([base, problem, [[o.layer, b.zone, block_rest(b)] for o, b in blocks]]),
                        "groups": state(above + [(o.layer, b.zone, b.values) for o, b in blocks]),
                        "verdict": str(rules.resolve(lid, z).verdict.value), "fields": own(layer.zones[z].values)}
        out["layers"][lid]["one_way"] = {
            "rest": rests[lid], "zones": zones, "fields": own(layer.defaults),
            "named": {o: sorted(p) for o, p in found.items() if o != lid}}
if len(sys.argv) > 4 and sys.argv[4] != "-":
    asked = json.loads(sys.argv[4])
    try:
        one_way(asked["groups"], set(asked["ledger"]))
    except Exception as e:  # a tree this cannot read says nothing, and then every edit counts as both ways
        out["one_way_failed"] = "%s: %s" % (type(e).__name__, e)
        for entry in out["layers"].values():
            entry.pop("one_way", None)
'''

#: Said of an edit in a place one of the commits' probes could not read this way.
UNREAD = "new, gone, or not read for direction in both commits"

#: The one way of naming another place that hands its lots that place's rules and nothing else.
POCKET = ["zone_rulings.*.of"]


# --- the judgement ----------------------------------------------------------------------


@dataclass(frozen=True)
class Judge:
    """What two probes' layers say about direction. ``active`` are the groups not lapsed."""

    base: Mapping[str, Any]
    new: Mapping[str, Any]
    active: tuple[Group, ...] = GROUPS

    def _side(self, side: Mapping[str, Any], lid: str) -> Mapping[str, Any] | None:
        return (side.get(lid) or {}).get("one_way")

    def _loosens(self, before: Mapping[str, Any], after: Mapping[str, Any], z: str) -> str | None:
        """Why a group of zone ``z`` may loosen, or None when every group is unchanged or only tightens."""
        a, b = before["groups"], after["groups"]
        by_name = {g.name: g for g in self.active}
        if before.get("verdict") != after.get("verdict") and any(x["h"] != b.get(n, {}).get("h") for n, x in a.items()):
            return f"the rules of {z} go from {before.get('verdict')} to {after.get('verdict')}"
        for name in sorted(set(a) | set(b)):
            x, y = a.get(name), b.get(name)
            if x is None or y is None:
                return f"{name} was not asked of both commits"
            if x["h"] == y["h"]:
                continue
            group = by_name.get(name)
            if group is None:
                return f"the declaration for {name} is not in use"
            if x["v"] is None or y["v"] is None:
                return f"{name} in {z}: a value with conditions"
            was, now = ({f: v.get(f, ABSENT) for f in group.fields} for v in (x["v"], y["v"]))
            if not group.tightens(was, now):
                return f"{name} in {z} goes from {list(was.values())} to {list(now.values())}, which can loosen it"
        return None

    def _undeclared(self, a: Mapping[str, Any], b: Mapping[str, Any]) -> str:
        x, y = a.get("fields", {}), b.get("fields", {})
        moved = sorted(f for f in set(x) | set(y) if x.get(f) != y.get(f))
        return "no direction is declared for " + (", ".join(moved) if moved else "what else changed there")

    def changed_groups(self, lid: str) -> list[str]:
        """The groups any zone of ``lid`` reads differently, for the note."""
        a, b = self._side(self.base, lid), self._side(self.new, lid)
        if a is None or b is None:
            return []
        return sorted({n for z in set(a["zones"]) & set(b["zones"]) for n, x in b["zones"][z]["groups"].items()
                       if x["h"] != a["zones"][z]["groups"].get(n, {}).get("h")})

    def zone(self, lid: str, z: str) -> str | None:
        """None when all that changed in this zone can only tighten it, else why it counts as both ways."""
        a, b = self._side(self.base, lid), self._side(self.new, lid)
        if a is None or b is None or z not in a["zones"] or z not in b["zones"]:
            return UNREAD
        x, y = a["zones"][z], b["zones"][z]
        if x["rest"] != y["rest"]:
            return self._undeclared(x, y)
        return self._loosens(x, y, z)

    def place(self, lid: str) -> str | None:
        """None when this place's own place-wide edit can only tighten, in every zone it reaches, else why not.

        A zone whose own block also changed is reached for that as well (its own
        ``zone:`` reason), so only its declared fields are judged here."""
        a, b = self._side(self.base, lid), self._side(self.new, lid)
        if a is None or b is None:
            return UNREAD
        if a["rest"] != b["rest"]:
            return self._undeclared(a, b)
        for under in sorted(x for x in {*self.base, *self.new} if x == lid or x.startswith(lid + "/")):
            if under not in self.base or under not in self.new:
                continue  # a place new or gone is reached on its own account
            before, after = self._side(self.base, under), self._side(self.new, under)
            if before is None or after is None:
                return UNREAD
            for z in sorted(set(before["zones"]) & set(after["zones"])):
                why = self._loosens(before["zones"][z], after["zones"][z], f"{under} {z}")
                if why:
                    return why
        return None

    def naming(self, lid: str, named: str) -> bool:
        """Whether ``lid`` is touched by a change to ``named`` only through the pockets read under it."""
        for side in (self.base, self.new):
            got = self._side(side, lid)
            if got is None or got["named"].get(named, POCKET) != POCKET:
                return False
            if named in (side.get(lid) or {}).get("names", ()) and named not in got["named"]:
                return False
        return True

    def settle(self, places: Iterable[str], zones: Iterable[tuple[str, str]]) -> tuple[dict[Any, str], dict[Any, str]]:
        """Of every changed place and zone (what incorporates or names one included), those that can
        only tighten, with why, and those that count as both ways, with why not."""
        places, zones = set(places), set(zones)
        against: dict[Any, str] = {}
        for lid in places:
            if why := self.place(lid):
                against[lid] = why
        for lid, z in zones:
            if why := self.zone(lid, z):
                against[(lid, z)] = why
        # What leans on a place that counts as both ways counts as both ways too, however far the chain runs.
        grew = True
        while grew:
            grew = False
            for side in (self.base, self.new):
                for lid in places - set(against):
                    for named in sorted(set((side.get(lid) or {}).get("names", ())) & places):
                        if named in against or not self.naming(lid, named):
                            against[lid] = f"names {named}, which " + (
                                "counts as both ways" if named in against else "it names for more than its pockets")
                            grew = True
                            break
                for lid, z in zones - set(against):
                    target = ((side.get(lid) or {}).get("like", {}).get(z) or {}).get("layer") or lid
                    if target != lid and target in against:
                        against[(lid, z)] = f"incorporates a zone of {target}, which counts as both ways"
                        grew = True
        why_of = {g.name: g.why for g in self.active}

        def said(lid: str) -> str:
            groups = self.changed_groups(lid)
            named = sorted(set((self.new.get(lid) or {}).get("names", ())) & places)
            return "; ".join(why_of[n] for n in groups if n in why_of) or (
                f"only its pockets read under {', '.join(named)} change" if named else "no value in force changed")

        return {k: said(k if isinstance(k, str) else k[0]) for k in places | zones if k not in against}, against


def reds(lots: Any, groups: Iterable[Group] = GROUPS) -> set[str]:
    """The RED lots no edit to ``groups`` can open: one of their binds is a check every group leaves
    fixed (:attr:`Group.fixed`), and makes them RED by itself, neither waived nor a near miss
    (:func:`flats.score.flags.colour`). A RED whose binds are not known is not one."""
    from flats.score import flags as flag_plan

    if "binds" not in lots:
        return set()
    named = [g.fixed for g in groups]
    fixed = frozenset.intersection(*named) if named else frozenset()
    rules = flag_plan.colour_rules()

    def stays(binds: Any) -> bool:
        held = [b for b in flag_plan.binds_from(binds) if b.check in fixed]
        return flag_plan.colour(held, (), rules=rules) is flag_plan.Colour.red

    red = lots[lots["colour"] == "red"]
    return {t for t, binds in zip(red["TLID"], red["binds"], strict=True) if stays(binds)}


# --- the control sample -----------------------------------------------------------------

#: The least lots of the control drawn from those left out (a direction wrong for 1 in 500 is seen
#: 19 times in 20), and the least from each edit that left lots out.
CONTROL_LOTS = 1500
CONTROL_FLOOR = 100


def control(left: Mapping[str, Iterable[str]], drawn: Iterable[str], known: set[str], *,
            size: int = CONTROL_LOTS, seed: int = 0) -> list[str]:
    """Lots to add to the ``drawn`` control so ``size`` of it, and some for every edit, were left out by one.

    ``left`` maps each one-way reason to the lots it left out; ``known`` are
    those a scan would screen and the base run did."""
    import random

    rng = random.Random(seed)
    picked = set(drawn)
    pools = {reason: sorted(set(ts) & known) for reason, ts in sorted(left.items())}
    total = len(set().union(*pools.values())) if pools else 0
    added: set[str] = set()
    for pool in pools.values():
        want = min(len(pool), max(CONTROL_FLOOR, -(-size * len(pool) // max(total, 1))))
        held = [t for t in pool if t in picked]
        rest = [t for t in pool if t not in picked]
        got = rng.sample(rest, max(0, min(len(rest), want - len(held))))
        picked.update(got)
        added.update(got)
    return sorted(added)


_RANK = {"green": 0, "yellow": 1, "unknown": 2, "red": 3}


def loosened(before: Mapping[str, Any], after: Mapping[str, Any], columns: Iterable[str]) -> bool:
    """Whether a lot left out as one-way answered better on one of ``columns`` once screened."""
    def rank(row: Mapping[str, Any], c: str) -> int:
        return _RANK.get(str(row.get(c)).lower(), 2)

    return any(c in before and c in after and rank(after, c) < rank(before, c) for c in columns)
