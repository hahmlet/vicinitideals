"""Maps kept between runs (:mod:`flats.kept`, FOLLOWUPS 509): the same answer
warm as cold, and a fresh reading whenever anything it rests on has moved."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import shapely
from shapely.geometry import LineString, Point, Polygon, mapping
from shapely.strtree import STRtree

from flats import kept
from flats.geom import corridor, curbs, driveway_spacing, durham_apron, minor_access, sewer_maps
from flats.geom import street_class, street_end, stub_end, stub_street, utility_maps
from flats.geom.sewer_maps import parse
from flats.rules import loader

pytestmark = pytest.mark.unit

#: What the audit hook below writes the files opened into, while a list.
_OPENED: list[str] | None = None


def _watch(event: str, args: tuple[Any, ...]) -> None:
    if event == "open" and _OPENED is not None and isinstance(args[0], (str, os.PathLike)):
        _OPENED.append(os.fspath(args[0]))


sys.addaudithook(_watch)


@pytest.fixture(autouse=True)
def fresh_process():
    """What a new process starts with: no street file in hand."""
    def forget() -> None:
        street_class.forget_maps()
        corridor.named_specs.cache_clear()
        loader.load_rules.last_problems = []

    forget()
    yield
    forget()


@pytest.fixture
def store(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "maps"
    monkeypatch.setenv(kept.ENV, str(root))
    monkeypatch.delenv("FLATS_TRACE", raising=False)
    return root


def _geojson(path: Path, feats: list[tuple[Any, dict[str, Any]]]) -> None:
    path.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "geometry": mapping(g), "properties": p} for g, p in feats],
    }), encoding="utf-8")


def _street(y: float, name: str, kind: int = 1500) -> tuple[Any, dict[str, Any]]:
    return LineString([(0, y), (400, y)]), {"PREFIX": "SE", "STREETNAME": name, "FTYPE": "ST", "TYPE": kind}


SEWER = parse({"reach_ft_per_dwelling": 200, "dwellings": 4, "front_ft": 50,
               "mains": {"util_mains": {"serves": ["or/x"]}}, "areas": {"util_area": {}}})
PIPES = utility_maps.parse({"layers": {
    "util_mains": {"kind": "main", "what": "a main", "off_ft": 7.5, "basis": "b"},
    "util_area": {"kind": "easement", "what": "an easement", "off_ft": 0, "basis": "b"},
}}, {})
#: One map with its own street file kept whole, one with the streets near it.
SPECS = {
    "near_map": street_class.ClassSpec(field="C", local=frozenset({"L", "LL"}), other=frozenset({"A"}),
                                       rank={"L": 0, "A": 1}, serves=("or/x",), dataset="street_class_portland"),
    "whole_map": street_class.ClassSpec(field="C", local=frozenset({"L"}), other=frozenset({"A"}),
                                        rank={"L": 0, "A": 1}, unlisted=0, serves=("or/x",),
                                        dataset="street_class_gresham"),
}


@pytest.fixture
def snap(tmp_path) -> Path:
    """A snapshot holding one small file of every kind the readers open."""
    at = tmp_path / "snap"
    at.mkdir()
    (at / "manifest.json").write_text(json.dumps({"datasets": {}}), encoding="utf-8")
    _geojson(at / f"{corridor.STREETS_KEY}.geojson",
             [_street(0, "OAK"), _street(200, "ELM"), _street(100, "BACK", 1600)])
    _geojson(at / "osm_roads.geojson", [(LineString([(0, 0), (400, 0)]), {"fclass": "residential"})])
    for key in ("street_class_portland", "street_class_gresham"):
        _geojson(at / f"{key}.geojson", [(LineString([(0, 0), (400, 0)]), {"C": "A"})])
    for key in {*corridor.CORRIDOR_MAPS, *corridor.LINE_MAPS}:
        props = {k: next(iter(v)) for k, v in (corridor.LINE_KEEP.get(key) or {}).items()}
        _geojson(at / f"{key}.geojson", [(LineString([(0, 0), (300, 0)]), props)])
    for spec in corridor.named_specs():
        _geojson(at / f"{spec.blocks}.geojson",
                 [(Polygon([(0, 0), (50, 0), (50, 50), (0, 50)]), {spec.zone_field: next(iter(spec.zones))})])
    corridor.named_specs.cache_clear()
    for key in curbs.CURB_KEYS:
        _geojson(at / f"{key}.geojson", [(LineString([(0, 15), (400, 15)]), {})])
    for key, field in curbs.WIDTH_KEYS.items():
        _geojson(at / f"{key}.geojson", [(LineString([(0, 0), (400, 0)]), {field: 30.0})])
    _geojson(at / "util_mains.geojson", [(LineString([(0, 5), (400, 5)]), {})])
    _geojson(at / "util_area.geojson", [(Polygon([(0, 0), (9, 0), (9, 9)]), {})])
    return at


def _parquet(path: Path, far: float = 400.0) -> Path:
    lines = [LineString([(0, 0), (far, 0)]), LineString([(200, 0), (200, 90)]), LineString([(0, 200), (50, 200)])]
    pd.DataFrame({"wkb": [shapely.to_wkb(g) for g in lines], "name": ["OAK", "ELM", "ASH"],
                  "type": [1500.0, 1500.0, 1500.0], "alley": [False, False, True]}).to_parquet(path)
    return path


@pytest.fixture
def streets(tmp_path) -> Path:
    return _parquet(tmp_path / "s1_streets.parquet")


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"lot_wkb": [shapely.to_wkb(Point(390, 20).buffer(10))]})


READERS = {
    "roads": lambda snap, streets: street_class.load_roads(snap),
    "class_maps": lambda snap, streets: street_class.load_class_maps(snap, specs=SPECS),
    "corridors": lambda snap, streets: corridor.load_maps(snap),
    "curbs": lambda snap, streets: curbs.load(snap),
    "sewer": lambda snap, streets: sewer_maps.load_maps(snap, SEWER),
    "utility-ground": lambda snap, streets: utility_maps.load_maps(snap, PIPES),
    "street_network": lambda snap, streets: durham_apron.load_street_network(streets),
    "street_ends": lambda snap, streets: street_end.street_end_column(_frame(), streets),
    "stub_ends": lambda snap, streets: stub_end.stub_end_column(_frame(), streets),
    "stub_streets": lambda snap, streets: stub_street.stub_street_column(_frame(), streets),
    "dead_ends": lambda snap, streets: minor_access._loaded(streets),
    "street_ends_met": lambda snap, streets: driveway_spacing.load_street_ends(
        streets, durham_apron.load_street_network(streets)),
    "osm": lambda snap, streets: street_class._load_osm(
        str(snap / "osm_roads.geojson"), *street_class._stamp(snap / "osm_roads.geojson")),
}


def _words(x: Any) -> Any:
    """Everything an answer holds, to compare two of them."""
    if isinstance(x, shapely.Geometry):
        return x.geom_type, shapely.to_wkb(x, include_srid=True)
    if isinstance(x, STRtree):
        return "tree", _words(x.geometries)
    if isinstance(x, np.ndarray):
        return "array", str(x.dtype), [_words(v) for v in x.tolist()]
    if isinstance(x, dict):
        return type(x).__name__, [(_words(k), _words(v)) for k, v in x.items()]
    if isinstance(x, (list, tuple)):
        return type(x).__name__, [_words(v) for v in x]
    if isinstance(x, (set, frozenset)):
        return type(x).__name__, sorted(map(repr, x))
    if hasattr(x, "__dict__") and type(x).__module__.startswith("flats"):
        held = x.__getstate__() if "__getstate__" in type(x).__dict__ else vars(x)
        return type(x).__name__, [(k, _words(v)) for k, v in sorted(held.items())]
    return type(x).__name__, repr(x)


def _seen(monkeypatch) -> list[tuple[str, bool, set[Path]]]:
    """Every keep() from here on: its name, whether it read afresh, and the
    files it stated."""
    calls: list[tuple[str, bool, set[Path]]] = []
    real = kept.keep

    def spy(name: str, make: Any, **k: Any) -> Any:
        read: list[int] = []

        def fresh() -> Any:
            read.append(1)
            return make()

        got = real(name, fresh, **k)
        stated = {Path(p).resolve() for p in (*k["files"].values(), *k.get("config", ())) if p is not None}
        calls.append((name, bool(read), stated))
        return got

    monkeypatch.setattr(kept, "keep", spy)
    return calls


def _ask(name: str, snap: Path, streets: Path, calls: list) -> tuple[Any, bool]:
    """The reader's answer in a process of its own, and whether it read afresh."""
    street_class.forget_maps()
    corridor.named_specs.cache_clear()
    calls.clear()
    got = _words(READERS[name](snap, streets))
    return got, next(read for n, read, _ in calls if n == name)


@pytest.mark.parametrize("name", READERS)
def test_a_kept_map_is_the_map_read(name, store, snap, streets, monkeypatch) -> None:
    calls = _seen(monkeypatch)
    cold, read = _ask(name, snap, streets, calls)
    assert read
    warm, read = _ask(name, snap, streets, calls)
    assert not read
    assert warm == cold
    monkeypatch.setenv(kept.ENV, "")
    plain, _ = _ask(name, snap, streets, calls)
    assert plain == cold


def _touched() -> list[tuple[str, str]]:
    """Each reader with each kind of file it rests on."""
    named = {s.blocks for s in corridor.named_specs()}
    kinds = {
        "roads": {corridor.STREETS_KEY},
        "osm": {"osm_roads"},
        "class_maps": {"manifest", corridor.STREETS_KEY, "osm_roads", "street_class_portland", "street_class_gresham"},
        "corridors": {"manifest", corridor.STREETS_KEY, *corridor.CORRIDOR_MAPS, *corridor.LINE_MAPS, *named},
        "curbs": {"manifest", *curbs.CURB_KEYS, *curbs.WIDTH_KEYS},
        "sewer": {"manifest", "util_mains", "util_area"},
        "utility-ground": {"manifest", "util_mains", "util_area"},
    }
    whole = [(n, "s1_streets") for n in READERS if n not in kinds]
    return sorted((n, k) for n, held in kinds.items() for k in held) + whole


@pytest.mark.parametrize(("name", "kind"), _touched())
def test_a_changed_file_is_read_again(name, kind, store, snap, streets, monkeypatch) -> None:
    """Changed or gone, whatever its date says; and the old answer serves
    again once the old content is back."""
    calls = _seen(monkeypatch)
    _, read = _ask(name, snap, streets, calls)
    assert read
    path = streets if kind == "s1_streets" else snap / ("manifest.json" if kind == "manifest" else f"{kind}.geojson")
    before, dated = path.read_bytes(), path.stat()
    if kind == "s1_streets":
        _parquet(path, 401.0)
    else:
        path.write_bytes(before + b" ")
    os.utime(path, ns=(dated.st_atime_ns, dated.st_mtime_ns))
    _, read = _ask(name, snap, streets, calls)
    assert read, "a changed file"
    path.write_bytes(before)
    os.utime(path)
    _, read = _ask(name, snap, streets, calls)
    assert not read, "a new date on the same content"
    if kind not in ("s1_streets", "osm_roads", corridor.STREETS_KEY):
        path.unlink()
        _, read = _ask(name, snap, streets, calls)
        assert read, "a file that is gone"


def test_the_rules_are_read_again_when_a_file_moves(store, tmp_path, monkeypatch) -> None:
    root = tmp_path / "jurisdictions"
    shutil.copytree(loader.CONFIG_ROOT / "or" / "washington", root / "or" / "washington")
    calls = _seen(monkeypatch)

    def ask() -> tuple[dict[str, Any], bool]:
        calls.clear()
        return loader.load_rules(root, strict=False), calls[0][1]

    cold, read = ask()
    assert read and cold and not loader.load_rules.last_problems
    warm, read = ask()
    assert not read and warm == cold and list(warm) == list(cold)
    assert loader.load_rules(root, on=date(2030, 1, 1)) == loader.load_rules(root, on=date(2030, 1, 1))
    file = next(root.rglob("durham.yaml"))
    before = file.read_text(encoding="utf-8")
    file.write_text(before + "\n# a word\n", encoding="utf-8")
    assert ask()[1], "a changed file"
    file.write_text(before, encoding="utf-8", newline="")
    (root / "or" / "washington" / "new.yaml").write_text("zones: [", encoding="utf-8")
    assert ask()[1], "a new file"
    assert loader.load_rules.last_problems
    assert ask()[1], "rules with a problem are never kept"


@pytest.mark.parametrize("name", [*READERS, "rules"])
def test_every_file_a_reader_opens_is_stated(name, store, snap, streets, monkeypatch) -> None:
    """The files opened while each kept answer is made, those of any other it
    is made from included, are among the files its key holds. (A parquet file
    is opened out of Python's sight: each such reader is handed its one file.)"""
    real = kept.keep
    asked: list[str] = []

    def spy(name: str, make: Any, **k: Any) -> Any:
        def fresh() -> Any:
            global _OPENED
            outer, _OPENED = _OPENED, []
            try:
                return make()
            finally:
                opened, _OPENED = _OPENED, outer
                if outer is not None:
                    outer += opened
                stated = {Path(p).resolve() for p in (*k["files"].values(), *k.get("config", ())) if p is not None}
                here = {Path(p).resolve() for p in opened}
                unsaid = {p for p in here - stated if (snap.parent in p.parents or kept._PACKAGE in p.parents)
                          and store.resolve() not in p.parents and p.suffix not in (".py", ".pyc")}
                assert not unsaid, name
                asked.append(name)

        return real(name, fresh, **k)

    monkeypatch.setattr(kept, "keep", spy)
    loader.load_rules(strict=False) if name == "rules" else READERS[name](snap, streets)
    assert name in asked


# --- the code ------------------------------------------------------------------


def test_the_code_a_reader_rests_on_is_followed_through_its_imports() -> None:
    held = {p.relative_to(kept._PACKAGE).as_posix() for p in kept.code_of("flats.geom.street_class")}
    # Its own, one imported inside a function, one that one imports, and this.
    assert {"geom/street_class.py", "ingest/delta.py", "ingest/sources.py", "rules/model.py", "kept.py"} <= held
    assert "ingest/quadfit.py" not in held


@pytest.mark.parametrize("file", ["geom/curbs.py", "ingest/delta.py", "kept.py"])
def test_changed_code_reads_afresh(file, store, snap, streets, monkeypatch) -> None:
    calls = _seen(monkeypatch)
    _ask("curbs", snap, streets, calls)
    assert not _ask("curbs", snap, streets, calls)[1]
    real = kept._content
    monkeypatch.setattr(kept, "_content", lambda p: "other" if p == kept._PACKAGE / file else real(p))
    assert _ask("curbs", snap, streets, calls)[1]


def test_changed_config_reads_afresh(store, snap, streets, monkeypatch) -> None:
    from flats.ingest.sources import CONFIG_PATH

    calls = _seen(monkeypatch)
    real = kept._content
    for name, file in (("class_maps", CONFIG_PATH), ("corridors", CONFIG_PATH), ("corridors", corridor.NAMED_PATH)):
        monkeypatch.setattr(kept, "_content", real)
        _ask(name, snap, streets, calls)
        assert not _ask(name, snap, streets, calls)[1]
        monkeypatch.setattr(kept, "_content", lambda p, file=file: "other" if Path(p) == file else real(p))
        assert _ask(name, snap, streets, calls)[1], file.name


def test_code_changed_since_the_process_began_keeps_nothing(store, snap, streets, monkeypatch) -> None:
    monkeypatch.setattr(kept, "_STARTED_NS", 0)
    calls = _seen(monkeypatch)
    for _ in range(2):
        assert _ask("curbs", snap, streets, calls)[1]
    assert not store.exists()


def test_other_packages_or_arguments_read_afresh(store, snap, monkeypatch) -> None:
    calls = _seen(monkeypatch)
    sewer_maps.load_maps(snap, SEWER)
    other = parse({"reach_ft_per_dwelling": 200, "dwellings": 4, "front_ft": 50,
                   "mains": {"util_mains": {"serves": ["or/x"], "exclude": {"K": ["Z"]}}}, "areas": {"util_area": {}}})
    sewer_maps.load_maps(snap, other)
    monkeypatch.setattr(kept, "_made_with", lambda: {"shapely": "9"})
    sewer_maps.load_maps(snap, SEWER)
    assert [read for _, read, _ in calls] == [True, True, True]


# --- the file ------------------------------------------------------------------


def _keep(make: Any, file: Path, **k: Any) -> Any:
    return kept.keep("t", make, module="flats.ingest.delta", files={"f": file}, **k)


@pytest.fixture
def one(tmp_path) -> Path:
    file = tmp_path / "in.txt"
    file.write_text("a", encoding="utf-8")
    return file


def _never() -> Any:
    raise AssertionError("read afresh")


@pytest.mark.parametrize("harm", ["cut", "altered", "empty", "renamed"])
def test_a_harmed_file_is_not_used_and_is_replaced(harm, store, one) -> None:
    _keep(lambda: "right", one)
    (path,) = store.glob("*.kept")
    blob = path.read_bytes()
    if harm == "renamed":
        # Another question's file under this one's name.
        _keep(lambda: "wrong", one, args="other")
        (other,) = set(store.glob("*.kept")) - {path}
        os.replace(other, path)
    else:
        path.write_bytes({"cut": blob[:-3], "altered": blob[:-3] + b"abc", "empty": b""}[harm])
    assert _keep(lambda: "right", one) == "right"
    assert _keep(_never, one) == "right"


def test_the_folder_serves_another_machine(store, one, tmp_path, monkeypatch) -> None:
    _keep(lambda: "right", one)
    shutil.copytree(store, tmp_path / "there")
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.setenv(kept.ENV, str(tmp_path / "there"))
    assert _keep(_never, Path(shutil.copy(one, tmp_path / "elsewhere"))) == "right"


def test_the_name_is_the_same_in_every_process(store) -> None:
    say = ("from flats import kept; from flats.geom.street_class import CLASS_MAPS;"
           "print(kept._said(tuple(CLASS_MAPS.items())))")
    said = {
        subprocess.run([sys.executable, "-c", say], check=True, capture_output=True, text=True,
                       cwd=kept._PACKAGE.parent, env={**os.environ, "PYTHONHASHSEED": seed}).stdout
        for seed in ("1", "2")
    }
    assert len(said) == 1


def test_an_input_that_moves_while_it_is_read_is_not_kept(store, one) -> None:
    def make() -> str:
        one.write_text("bb", encoding="utf-8")
        return "from a or from bb"

    _keep(make, one)
    assert not list(store.glob("*.kept"))


def test_what_does_not_come_back_the_same_is_not_kept(store, one) -> None:
    ring = shapely.LinearRing([(0, 0), (1, 0), (1, 1)])
    assert _keep(lambda: [ring], one) == [ring]
    assert _keep(lambda: threading.Lock(), one)
    assert _keep(lambda: "x", one, args=object()) == "x"
    assert not list(store.glob("*")) if store.exists() else True


def test_shapes_and_who_shares_them_come_back(store, one) -> None:
    line = shapely.set_srid(LineString([(0.1, 1 / 3, 7.0), (2e-9, 5, 1)]), 2913)
    held = {"a": (line, line), "tree": STRtree([line]), "none": None}
    _keep(lambda: held, one)
    got = _keep(_never, one)
    assert _words(got) == _words(held)
    assert got["a"][0] is got["a"][1]
    assert shapely.get_srid(got["a"][0]) == 2913


def test_two_answers_share_the_one_street_file(store, snap) -> None:
    for _ in range(2):
        street_class.forget_maps()
        maps = {m.key: m for m in street_class.load_class_maps(snap, specs=SPECS)}
        again = {m.key: m for m in street_class.load_class_maps(snap, specs=SPECS)}
        roads = street_class.load_roads(snap)
        assert maps["whole_map"].streets is again["whole_map"].streets is roads.lines
        assert maps["near_map"].streets is not roads.lines


def test_many_at_once(store, one) -> None:
    got: list[Any] = []
    big = [Point(i, i) for i in range(2000)]
    each = [threading.Thread(target=lambda: got.append(len(_keep(lambda: big, one)))) for _ in range(8)]
    for t in each:
        t.start()
    for t in each:
        t.join()
    assert got == [2000] * 8
    assert [p.suffix for p in store.iterdir()] == [".kept"]


def test_the_longest_unused_go_first(store, one, monkeypatch) -> None:
    for n in range(3):
        _keep(lambda: os.urandom(100_000), one, args=n)
    first, second, third = sorted(store.glob("*.kept"), key=lambda p: p.stat().st_mtime_ns)
    os.utime(first, (3e8, 3e8))
    os.utime(second, (1e8, 1e8))
    os.utime(third, (2e8, 2e8))
    dead = store / ".dead.part"
    dead.write_bytes(b"x")
    os.utime(dead, (1e8, 1e8))
    monkeypatch.setenv(kept.LIMIT_ENV, "0.00025")
    _keep(lambda: os.urandom(100_000), one, args="new")
    held = set(store.iterdir())
    assert first in held and len(held) == 2 and not dead.exists()


def test_off_by_default_and_while_tracing(one, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv(kept.ENV, raising=False)
    assert kept.where() is None
    with kept.using(tmp_path / "m"):
        assert kept.where() == tmp_path / "m"
        monkeypatch.setenv("FLATS_TRACE", "1")
        assert kept.where() is None
        assert [_keep(lambda: "x", one) for _ in range(2)] == ["x", "x"]
    assert not (tmp_path / "m").exists()
    assert kept.ENV not in os.environ


def test_a_folder_that_cannot_be_written_is_no_harm(one, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(kept.ENV, str(one / "under a file"))
    assert _keep(lambda: "x", one) == "x"
