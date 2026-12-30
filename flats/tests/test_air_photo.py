"""The state's photo is laid on the lot lines, not 3.6 ft off them (FOLLOWUPS 586)."""

from __future__ import annotations

import importlib.util
import io
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
pytest.importorskip("pyproj")
np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("flats_air_photo", ROOT / "scripts" / "flats_air_photo.py")
air = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(air)

#: Hillsboro, Portland, Gresham, Oregon City, Canby: one point each, in 2913.
PLACES = [(7607334.0, 690042.0), (7659658.0, 698500.0), (7694464.0, 672400.0), (7660288.0, 615487.0), (7639186.0, 593804.0)]

#: One mark on the ground: the same latitude and longitude in both, for the two datums are one.
MARK_LONLAT = (-122.6, 45.5)


def _server(mark_xy, seen):
    """A photo server that holds its picture in its own coordinates: dark, a light cross at the mark."""

    def ask(url, q):
        seen.append(q)
        w, h = (int(v) for v in q["size"].split(","))
        x0, y0, x1, y1 = (float(v) for v in q["bbox"].split(","))
        x = x0 + (np.arange(w) + 0.5) * (x1 - x0) / w
        y = y1 - (np.arange(h) + 0.5) * (y1 - y0) / h
        a = np.zeros((h, w), dtype="uint8")
        a[:, abs(x - mark_xy[0]) < 1.0] = 255
        a[abs(y - mark_xy[1]) < 1.0, :] = 255
        out = io.BytesIO()
        Image.fromarray(a).save(out, "png")
        return out.getvalue()

    return ask


def _cross(picture, half):
    """Where the cross lies, feet east and north of the picture's middle."""
    a = np.asarray(picture.convert("L"), dtype=float)
    n = len(a)
    at = ((np.arange(n) + 0.5) / n * 2 - 1) * half
    # the arms are read at the picture's edge, clear of each other
    e, s = a[: n // 8].mean(0), a[:, : n // 8].mean(1)
    return float((e * at).sum() / e.sum()), -float((s * at).sum() / s.sum())


@pytest.mark.parametrize("name", ["state-2022", "state-2024", "city-winter-2024"])
def test_a_mark_on_the_ground_lands_on_its_own_lot_coordinates(name):
    from pyproj import CRS, Transformer

    def at(epsg):
        crs = CRS.from_epsg(epsg)
        return Transformer.from_crs(crs.geodetic_crs, crs, always_xy=True).transform(*MARK_LONLAT)

    seen = []
    x, y = at(air.LOTS_EPSG)
    got = air.photo(name, x - 5, y + 3, 40, 400, ask=_server(at(air.PHOTOS[name][1]), seen))
    # the state's grid leans about a degree and a half off the lots', hence the width
    assert _cross(got, 40) == pytest.approx((5, -3), abs=1.2)
    assert {q["bboxSR"] for q in seen} == {q["imageSR"] for q in seen} == {str(air.PHOTOS[name][1])}


@pytest.mark.parametrize(("x", "y"), PLACES)
def test_no_datum_step_is_taken_between_the_lots_and_the_state_photo(x, y):
    """The wrong step moves the ground 3.6 ft east and 2 ft south; the right one is none."""
    from pyproj import CRS, Transformer

    lots, other = CRS.from_epsg(air.LOTS_EPSG), CRS.from_epsg(air.STATE_EPSG)
    lon, lat = Transformer.from_crs(lots.geodetic_crs, lots, always_xy=True).transform(x, y, direction="INVERSE")
    back = Transformer.from_crs(other.geodetic_crs, other, always_xy=True).transform(*air.harn_to(air.STATE_EPSG)(x, y), direction="INVERSE")
    assert (abs(back[0] - lon) + abs(back[1] - lat)) * 365_000 < 0.05


def test_the_state_photo_is_never_asked_for_in_the_lots_coordinates():
    for name, (url, epsg, _ft) in air.PHOTOS.items():
        assert ("oregonexplorer" in url) == (epsg != air.LOTS_EPSG), name
    # one place asks: a second script would have to get this right again
    asks = {p.name for d in ("scripts", "flats", "app") for p in (ROOT / d).rglob("*.py")
            if p.name != "test_air_photo.py" and "imagery.oregonexplorer.info" in p.read_text(encoding="utf-8", errors="ignore")}
    assert asks == {"flats_air_photo.py"}


def test_no_measured_strip_rests_on_a_photo_that_was_laid_wrong():
    from flats.geom import others_way as ow

    old = [w.tlid for ways in ow.load().values() for w in ways
           if w.status == ow.MEASURED and (w.source == "OSIP 2022 aerial" or w.source.startswith("Esri"))]
    assert not old
