"""One window of an elevation model, as the file holds it.

:class:`flats.fit.slope.Terrain` and :class:`flats.foundation.terrain.Dem` read
the ground under a lot a small window at a time. A window that hangs off the
model's edge is read boundless, which rasterio does by writing a virtual file
round the model and opening it: near a hundredth of a second a window, on a
lot that asks for hundreds. Nearly every window lies wholly on its model, and
one that does holds the same cells read plainly (FOLLOWUPS 289).
"""

from __future__ import annotations

from typing import Any


def elevations(ds: Any, win: Any) -> Any:
    """The first band of ``ds`` inside ``win`` (whole cells), NaN off the
    model, as 64-bit floats. A cell the model has no elevation for is NaN or
    the model's own no-data figure: the caller reads both."""
    import numpy as np

    on_it = (
        win.col_off >= 0
        and win.row_off >= 0
        and win.col_off + win.width <= ds.width
        and win.row_off + win.height <= ds.height
    )
    if on_it:
        return ds.read(1, window=win).astype(np.float64)
    return ds.read(1, window=win, boundless=True, fill_value=np.nan, masked=False).astype(np.float64)


__all__ = ["elevations"]
