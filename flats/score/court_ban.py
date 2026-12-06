"""A parking court the code lets in only through an application not credited.

Hillsboro's South Hillsboro (12.65.520.G) and Witch Hazel Village South
(12.68.520.E) plan districts: "Alternative access for residential
development, such as court yards and parking courts, may be approved as part
of a PUD application". Steph ruled 2026-11-28 that a quadplex on an ordinary
existing lot there may not use one: "Red" (rulings.yaml
``2026-11-28-hillsboro-pud-parking-court-red``). The zone layer states it as
``parking_court_prohibited``; this module turns it into the ``parking_court``
check, which no adjustment or variance carries
(:data:`flats.score.relief.NO_ZONING_RELIEF`).

Every shape the fit tries -- a row behind the building, a court beside it, a
column along a side alley -- is a court the design parks its cars in, so all
of them fail. Only a design that parks nothing on the lot (``street_only``,
or a floor of zero) or parks under its own floor (``tuck_under``) passes;
no pod on file does either.
"""

from __future__ import annotations

import math

from flats.designs.model import Design, ParkingConfig
from flats.rules.resolver import ZoneResolution
from flats.score.slack import CheckResult, SlackPolicy

#: The check's name, and the field it reads.
PARKING_COURT = "parking_court"
PARKING_COURT_FIELD = "parking_court_prohibited"

#: A court that is a "parking lot" whose construction owes an on-site street
#: connection the pod's lot cannot carry: Washington County's Local Street
#: Connectivity Lands, where CDC 408-2.1 C applies the review standards "To
#: construction of new parking lots" with no Middle Housing exception and
#: 408-6.2 asks on-site streets (Steph 2026-12-05, rulings.yaml
#: ``2026-12-05-washco-parking-lot-definition``: "If we have to build a
#: street connection, the lots won't work anyways"). The same shape of
#: check: every court the fit can try is the parking lot, so all fail.
PARKING_LOT_STREET = "parking_lot_street"
PARKING_LOT_STREET_FIELD = "parking_lot_street_required"

#: Parking arrangements that put no court on the lot.
_NO_COURT = frozenset({ParkingConfig.tuck_under, ParkingConfig.street_only})


def court_stalls(design: Design) -> int:
    """Stalls the design parks in a court on the lot; 0 where it has none."""
    parking = design.parking
    if not parking.parks or parking.config in _NO_COURT:
        return 0
    return math.ceil(round(design.stalls_required, 6))


def parking_court_check(
    rules: ZoneResolution, design: Design, policy: SlackPolicy, where: str | None = None
) -> CheckResult | None:
    """The court's stalls against a ceiling of none, where the code bans it.

    ``None`` where the layer does not state the ban as True: absent (the
    condition false, or the field not encoded) runs nothing. A lot the plan
    district's line cuts is held off GREEN by the drawn-area condition
    itself, not here.
    """
    if rules.get(PARKING_COURT_FIELD) is not True:
        return None
    return policy.evaluate(
        PARKING_COURT,
        float(court_stalls(design)),
        0.0,
        is_maximum=True,
        jurisdiction=where,
    )


def parking_lot_street_check(
    rules: ZoneResolution, design: Design, policy: SlackPolicy, where: str | None = None
) -> CheckResult | None:
    """The court's stalls against a ceiling of none, where building the
    court as a parking lot owes a street connection
    (:data:`PARKING_LOT_STREET_FIELD`). ``None`` where the layer does not
    state it True; a lot the drawn lands cut is held off GREEN by the
    drawn-area condition itself, not here."""
    if rules.get(PARKING_LOT_STREET_FIELD) is not True:
        return None
    return policy.evaluate(
        PARKING_LOT_STREET,
        float(court_stalls(design)),
        0.0,
        is_maximum=True,
        jurisdiction=where,
    )
