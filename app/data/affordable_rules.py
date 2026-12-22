"""Built-in rule sets for affordable units that earn a property tax
exemption (FOLLOWUPS 273).

A rule set is one place's program: its rent limits by bedroom count, the
utility allowance schedule tenants' rents are reduced by, growth rates, and
the water/sewer discount (RAMP in Portland). The organization can override a
rule set in settings (org setting ``affordable_rule_sets``, the same JSON
shape); these built-in values are the fallback and are updated in code when
the public tables change.

Portland NPLTE (nonprofit low-income housing limited tax exemption, ORS
307.540-.548, City Code 3.101), sources kept in docs/reference/:
- PHB "2026 Income and Rent Limits" (effective 2026-05-01): maximum monthly
  rent including utilities at 60% MFI by bedroom count.
- Home Forward "Schedule of Utility Allowances" (initial lease-ups
  2026-06-01, annuals 2026-07-01).
- Portland Water Bureau RAMP (portland.gov/water/ramp): tier A = 70-100% of
  square footage serving low-income tenants, 50% off sewer/stormwater and
  20% off water; tier B = all other properties, 35% / 14%.
- PHB NPLTE page: apply by January 31, the exemption runs July 1 - June 30;
  60% MFI households in the first year; program extended to 2033.

Eugene LIRHPTE (low-income rental housing property tax exemption, ORS
307.515-.523, Eugene Code 2.937-2.940, Resolution 5459 of 2025-10-27;
FOLLOWUPS 305), sources in docs/reference/:
- City of Eugene "LIRHPTE Frequently Asked Questions" (updated 2026-06-12):
  2026 rent/housing payment limits at 60% AMI by bedroom count (HUD); a
  501(c)(3) may apply for an existing building; only the units that meet
  the limits (and the common area serving them) are exempt; 20 years,
  renewable; applications before December 1 of the year before the tax
  year; the exemption year starts July 1. The printed 5-bedroom limit
  ($1,033, the studio figure) is a misprint and is left out: a 5-bedroom
  takes the 4-bedroom limit, the cautious side.
- Resolution 5459 Exhibit A: applications filed before July 1, 2030; the
  rent must "reflect the full value of the property tax exemption" (Steph
  2026-12-20: model Eugene like Portland - capped units pay no tax and the
  deal keeps the saving less the rent given up).
- Homes for Good (Lane County's housing authority) 2026 utility allowances,
  multi-family, Eugene (EWEB), effective 2026-01-01, and its 2026 water,
  sewer and trash schedule (EWEB water, City of Eugene sewer, Sanipac
  Eugene trash). Eugene has no water/sewer discount like Portland's RAMP.
"""

from __future__ import annotations

import copy

# Utility allowance end uses a multi-family building can have, by bedroom
# count 0..7 (Home Forward 2026). Keys are stable; labels are for display.
_HF_2026_UA: dict[str, dict] = {
    "electric_service": {"label": "Electric -- monthly service charge", "group": "Electric",
                         "by_beds": [14, 14, 14, 14, 14, 14, 14, 14]},
    "lights_refrig": {"label": "Lights & refrigerator", "group": "Electric",
                      "by_beds": [24, 33, 43, 52, 66, 76, 86, 96]},
    "fan": {"label": "Fan", "group": "Electric", "by_beds": [4, 5, 7, 8, 11, 12, 14, 15]},
    "air_conditioning": {"label": "Air conditioning", "group": "Electric",
                         "by_beds": [17, 24, 31, 37, 48, 54, 62, 69]},
    "electric_cooking": {"label": "Cooking (electric)", "group": "Electric",
                         "by_beds": [9, 13, 17, 21, 26, 30, 34, 38]},
    "electric_hot_water": {"label": "Hot water (electric)", "group": "Electric",
                           "by_beds": [43, 60, 77, 94, 119, 136, 155, 173]},
    "electric_heat_new_multiplex": {"label": "Space heat, electric (new / weatherized multiplex)",
                                    "group": "Electric",
                                    "by_beds": [34, 47, 58, 71, 82, 95, 107, 119]},
    "electric_heat_existing_multiplex": {"label": "Space heat, electric (existing multiplex, pre-1980)",
                                         "group": "Electric",
                                         "by_beds": [65, 89, 110, 136, 157, 180, 204, 227]},
    "gas_service": {"label": "Gas -- monthly service charge", "group": "Gas",
                    "by_beds": [10, 10, 10, 10, 10, 10, 10, 10]},
    "gas_cooking": {"label": "Cooking (gas)", "group": "Gas", "by_beds": [6, 8, 10, 12, 16, 18, 21, 23]},
    "gas_hot_water": {"label": "Hot water (gas)", "group": "Gas",
                      "by_beds": [15, 21, 27, 33, 42, 47, 54, 60]},
    "gas_heat_new_multiplex": {"label": "Space heat, gas (new / weatherized multiplex)", "group": "Gas",
                               "by_beds": [13, 18, 22, 28, 32, 37, 41, 46]},
    "gas_heat_existing_multiplex": {"label": "Space heat, gas (existing multiplex, pre-1980)",
                                    "group": "Gas", "by_beds": [29, 40, 49, 61, 70, 81, 91, 102]},
    "water_portland": {"label": "Water (inside Portland)", "group": "Water / sewer / garbage",
                       "by_beds": [26, 37, 47, 58, 74, 84, 96, 107]},
    "sewer_multifamily": {"label": "Sewer (multi-family)", "group": "Water / sewer / garbage",
                          "by_beds": [69, 83, 97, 111, 133, 147, 163, 178]},
    "garbage": {"label": "Garbage / recycling", "group": "Water / sewer / garbage",
                "by_beds": [45, 45, 45, 45, 45, 45, 45, 45]},
    "tenant_refrigerator": {"label": "Tenant-owned refrigerator", "group": "Appliances",
                            "by_beds": [8, 8, 8, 8, 8, 8, 8, 8]},
    "tenant_range": {"label": "Tenant-owned range", "group": "Appliances",
                     "by_beds": [6, 6, 6, 6, 6, 6, 6, 6]},
}

PORTLAND_NPLTE: dict = {
    "key": "portland_nplte",
    "name": "Portland -- Nonprofit Low-Income Housing Tax Exemption (NPLTE)",
    "source_note": "PHB 2026 limits, Home Forward 2026 allowances",
    # Cities the program runs in. A property recorded in another city is
    # not judged by these limits (FOLLOWUPS 304); unknown city = judged.
    "places": ["Portland"],
    "ami_pct": 60,
    # Maximum monthly GROSS rent (rent + required fees + utility allowance)
    # at 60% MFI, by bedroom count. PHB 2026, effective 2026-05-01.
    "rent_limits": {"0": 1348, "1": 1444, "2": 1732, "3": 2001, "4": 2233, "5": 2463, "6": 2694},
    "rent_limits_year": 2026,
    "rent_limit_growth_pct": 3.0,
    "utility_allowances": _HF_2026_UA,
    "utility_allowance_year": 2026,
    "utility_allowance_growth_pct": 5.0,
    "utility_allowance_growth_until_year": 2027,
    "utility_allowance_growth_after_pct": 3.0,
    "fee_growth_pct": 0.0,
    # Capped rents and the exemption year start July 1; apply by Jan 31.
    "year_start_month": 7,
    "application_deadline_month": 1,
    "application_deadline_day": 31,
    "program_end_year": 2033,
    # Operating year whose NOI decides (the bank's DSCR test year).
    "test_operating_year": 3,
    "ramp": {
        "tier_a_min_share_pct": 70.0,
        "tier_a": {"sewer_pct": 50.0, "water_pct": 20.0},
        "tier_b": {"sewer_pct": 35.0, "water_pct": 14.0},
    },
}

# Homes for Good 2026 multi-family allowances, Eugene (EWEB), by bedroom
# count 0..5 (a larger unit takes the 5-bedroom figure). Keys match
# Portland's where the end use is the same, so a deal's tenant-paid
# utilities carry over.
_HFG_2026_EUGENE_UA: dict[str, dict] = {
    "electric_service": {"label": "Electric -- monthly charge", "group": "Electric",
                         "by_beds": [30, 30, 30, 30, 30, 30]},
    "lights_refrig": {"label": "Other electric (lights, appliances)", "group": "Electric",
                      "by_beds": [17, 20, 27, 35, 43, 50]},
    "air_conditioning": {"label": "Air conditioning", "group": "Electric", "by_beds": [1, 1, 2, 2, 3, 3]},
    "electric_cooking": {"label": "Cooking (electric)", "group": "Electric",
                         "by_beds": [4, 5, 8, 10, 12, 14]},
    "electric_hot_water": {"label": "Hot water (electric)", "group": "Electric",
                           "by_beds": [11, 13, 17, 20, 24, 27]},
    "electric_heat": {"label": "Space heat (electric)", "group": "Electric",
                      "by_beds": [16, 18, 25, 31, 37, 43]},
    "gas_service": {"label": "Gas -- monthly charge", "group": "Gas", "by_beds": [10, 10, 10, 10, 10, 10]},
    "gas_cooking": {"label": "Cooking (gas)", "group": "Gas", "by_beds": [4, 4, 7, 8, 11, 12]},
    "gas_hot_water": {"label": "Hot water (gas)", "group": "Gas", "by_beds": [9, 11, 15, 20, 24, 28]},
    "gas_heat": {"label": "Space heat (gas)", "group": "Gas", "by_beds": [28, 33, 39, 43, 48, 53]},
    "water_eugene": {"label": "Water (EWEB)", "group": "Water / sewer / garbage",
                     "by_beds": [32, 32, 35, 37, 40, 45, 49]},
    "sewer_multifamily": {"label": "Sewer (City of Eugene)", "group": "Water / sewer / garbage",
                          "by_beds": [58, 59, 68, 78, 87, 97, 103]},
    "garbage": {"label": "Garbage (Sanipac, Eugene)", "group": "Water / sewer / garbage",
                "by_beds": [29, 29, 29, 29, 29, 29, 29]},
    "tenant_refrigerator": {"label": "Tenant-owned refrigerator", "group": "Appliances",
                            "by_beds": [12, 12, 12, 12, 12, 12]},
    "tenant_range": {"label": "Tenant-owned range / microwave", "group": "Appliances",
                     "by_beds": [11, 11, 11, 11, 11, 11]},
}

EUGENE_LIRHPTE: dict = {
    "key": "eugene_lirhpte",
    "name": "Eugene -- Low-Income Rental Housing Property Tax Exemption (LIRHPTE)",
    "source_note": "City of Eugene / HUD 2026 limits, Homes for Good 2026 allowances",
    "places": ["Eugene"],
    "ami_pct": 60,
    # Maximum monthly rent/housing payment at 60% AMI (HUD 2026, City of
    # Eugene FAQ 2026-06-12). No 5-bedroom figure: see the module note.
    "rent_limits": {"0": 1033, "1": 1107, "2": 1329, "3": 1535, "4": 1713},
    "rent_limits_year": 2026,
    "rent_limit_growth_pct": 3.0,
    "utility_allowances": _HFG_2026_EUGENE_UA,
    "utility_allowance_year": 2026,
    "utility_allowance_growth_pct": 3.0,
    "fee_growth_pct": 0.0,
    # Apply before December 1; the exempt year starts the next July 1.
    "year_start_month": 7,
    "application_deadline_month": 11,
    "application_deadline_day": 30,
    "applications_until": "2030-06-30",
    "test_operating_year": 3,
}

BUILTIN_RULE_SETS: dict[str, dict] = {
    PORTLAND_NPLTE["key"]: PORTLAND_NPLTE,
    EUGENE_LIRHPTE["key"]: EUGENE_LIRHPTE,
}
DEFAULT_RULE_SET = PORTLAND_NPLTE["key"]
# Org setting: the gain a unit must beat, $ per unit per month, to go
# affordable (Steph 2026-12-13: "saving $1/month isn't worth it").
DEFAULT_MIN_GAIN_PER_UNIT_MONTHLY = 25.0


def builtin_rule_sets() -> dict[str, dict]:
    """A deep copy, safe to edit."""
    return copy.deepcopy(BUILTIN_RULE_SETS)
