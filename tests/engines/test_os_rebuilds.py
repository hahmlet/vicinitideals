"""Validation rebuilds of four more real Freddie Mac-enhanced 501(c)(3) bond
closings (FOLLOWUPS 308, Steph 12-20: "All three"; Clipper Cove added from
her EMMA download 12-20), done the way ``test_crenshaw_rebuild.py`` rebuilt
4252 Crenshaw.

Each closing is entered as an ordinary deal with generic settings only, then
computed by the real engine and read back against two printed answer keys:

- the senior official statement (``C:/Users/Steph/Downloads/Credit
  Enhanced/<CUSIP>.pdf``): each use to the cent, the senior bonds' par,
  coupon, semiannual dates and sinking fund, the Class A discount, and the
  sponsor's Class B, left for the app to size, coming out at its par (part of
  it issued in kind for the purchase rights, a use of the same amount);
- the junior bonds' Limited Offering Memorandum (FOLLOWUPS 314, Steph's EMMA
  downloads 12-26; the Class B bonds have no papers of their own, so their
  terms are the Class A memorandum's): the junior coupons, whether unpaid
  interest builds up, "Available Cash Flow" and the order it is paid in,
  the fees, the Coverage Test, and the base-case projection in its
  Appendix B, entered as the property's running figures and read back.

The four deals:

- Elliot Baymeadows, Jacksonville FL, 352 units, Public Finance Authority,
  delivered 7/9/2025. Senior 74441XJG5 (sources and uses page 23); Class A
  74441XJH3, memorandum of 6/25/2025 and its supplement of 7/23/2025.
- Evergreen Heights (fka Avana San Jose), 220 units, CSCDA, delivered
  9/11/2026. Senior 13079PC68 (page 20); 2026 Series H-S-A 13079PC76.
- Paddock Club & Fairways, Columbia SC, 336 + 240 units, SC JEDA, delivered
  3/12/2025. Senior 837031H63 (page 22); Class A 837031H71. The two
  properties are one property here: neither paper splits a source, a use or
  the projection by property except the capital work, and both pool the cash
  under one definition.
- Clipper Cove, Boynton Beach FL, 384 units, Public Finance Authority,
  delivered 5/15/2026. Senior 74441XJR1 (pdf p.26); Class A 74441XJS9.

Memorandum pages are cited "LOM pdf N" (the PDF page; the printed page is
N - 8 for Elliot and Clipper, N - 10 for Evergreen and Paddock).

Still ASSUMED (no paper prints them): nothing about the money in or out
except what the projections' own footnotes give. The projections' rates for
Freddie's credit enhancement and servicing (each "all-in" senior rate less
the coupon) and for the Conventional Loan are the borrower's assumptions as
printed, not the loan documents.

What the engine cannot represent, left out on purpose (FOLLOWUPS 314; the
checks add back what they move, and say so):

1. Investment earnings on the debt service and operating reserves (each
   memorandum's "Investment Earnings" row, part of Available Cash Flow): the
   engine's held reserves earn nothing.
2. Target amortization of Class A paid from Available Cash Flow ahead of the
   fees and Class B (Clipper and Evergreen): a junior paid from leftover cash
   either pays only interest or puts its whole share into principal. Class A
   here pays interest only and is repaid at the sale, so its printed interest
   falls each year and the engine's does not.
3. Class B's current interest capped at 7% (plus 7% on deferred interest)
   while it accrues 10%, the deferred part payable only at the sale or the
   tender: one rate here, 10%, compounding. Where the cap would bind, the
   excess goes to the Surplus Fund and redeems Class A; the engine pays it
   to Class B instead. Not tested: Elliot's Class B is always paid under 7%
   of par, the others at times above it (the cap also counts 7% on the
   deferred interest).
4. Overdue Class A interest at a Default Rate of the coupon plus 2%
   (Clipper; Evergreen's and Paddock's indentures too): it compounds at the
   coupon here, as the Elliot paper and the other bodies print it.
5. The projections pay Class B and the fees partly out of the borrower's
   own share (Elliot's 25%, Paddock's 25%, Evergreen's 15% in years 1-2); the
   indentures pay them from Available Cash Flow, as entered.
6. The reserves released at the tender to redeem Class A (Elliot $1,235,000,
   Clipper $1,770,000, Paddock $2,140,000, Evergreen with its year-10
   redemption): the reserves are entered as spent uses.
7. Paddock's Managing Member Fee ($55,296 growing 3%, first of the three fees
   behind Class B) and its $50-a-unit Capital Expense deposit ahead of Class
   A: the engine takes one fee behind each loan (here the asset manager's
   $150,000 and the manager's 1%) and no deposit inside the share.

Not entered either: the incentive fee's $2,500 a month floor with the
management fee (Elliot, Clipper, Paddock), which never binds at these rents.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import DEBT_SERVICE_LINE_LABEL
from app.engines.cashflow import OID_LABEL_SUFFIX, compute_cash_flows
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import ProjectType, UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org
from tests.engines.test_crenshaw_rebuild import (
    Projection,
    _loan,
    _paid,
    by_year,
    check_projection,
    enter_projection,
    loan_carry,
    loan_payment,
)

D = Decimal
CENT = D("0.01")
# Every Class B memorandum prints 10% on the original principal, deferred
# interest bearing 10% (Elliot LOM pdf 29, 147; Clipper pdf 28, 149;
# Evergreen pdf 30, 159; Paddock pdf 31, 131).
CLASS_B_RATE = D("10")


@dataclass
class Closing:
    name: str
    units: int
    mgmt_pct: str                # the manager's fee, an operating expense
    uses: dict[str, str]         # as printed, to the cent
    os_total: str                # total sources as printed (net of the discount)
    senior: str
    senior_rate: str
    sinking: list[int]           # semiannual payments before the end of the 10 years
    end_payoff: str              # what the 10th year leaves owed (tender or bullet)
    ce_fee_pct: float            # Freddie's credit enhancement + servicing
    conventional: str
    conv_rate: str
    conv_io: int                 # months interest only
    conv_years: int              # then level payments over this many years
    class_a: str
    class_a_rate: str
    class_a_discount: str
    class_a_reserve: str         # use label of the Class A debt service reserve
    class_b: str
    share_pct: int               # "Available Cash Flow"
    coverage_test: str           # Class A coverage the borrower covenants
    fee_label: str
    fee_annual: int
    fee_growth: int
    fee_after: str               # "a" (behind Class A interest) or "b" (behind Class B)
    in_kind: str                 # use label of the Class B issued in kind
    projection: Projection
    fee_revenue_pct: str = "0"   # the manager's incentive fee, folded into the fee above
    issuer_fee_pct: float | None = None
    issuer_fee_basis: str = "outstanding"
    issuer_fee_bounds: tuple[int | None, int | None] | None = None   # ($ floor, $ cap) a year
    sinking_gap: int = 0         # half years between the last sinking payment and the end
    printed_fees: tuple[range, list[int]] | None = None   # the fees row, years read back
    class_a_targets: list[int] | None = None   # Target Outstanding Balances, each date


ELLIOT = Closing(
    name="Elliot Baymeadows", units=352, mgmt_pct="2.5",
    uses={
        # Project Account $36,380,629.91 + 2025 Project Account $14,869,370.09
        "Acquisition (Senior + Subordinate Project Accounts)": "51250000.00",
        "Capital Expenditures": "3976240.00",
        "Working Capital Expense Account": "725043.84",
        "Tax Escrow Account": "820000.00",
        "Class A Debt Service Reserve Fund": "754537.50",
        "Operating Reserve Fund": "480965.77",
        "Project Administrator Fee": "1250000.00",
        "Project Administrator Fee (Class B Bonds)": "5000000.00",
        "Financing Costs": "2473130.09",
    },
    os_total="66729917.20", senior="42600000", senior_rate="4.50",
    # Page 11: 1/1/2033 to 7/1/2035; the last $240,000 rides with the tender.
    sinking=[205000, 215000, 220000, 230000, 230000, 240000], end_payoff="41260000",
    # LOM pdf 101 (App. B-1): the senior bonds "all-in" at 5.44% with Freddie's
    # fees, so 0.94% over the 4.50% coupon; the Conventional Loan at 5.75%,
    # interest only for 7 years, then 35-year amortization.
    ce_fee_pct=0.94,
    conventional="1300000", conv_rate="5.75", conv_io=84, conv_years=35,
    # LOM pdf 2: 7.125%, maturity 7/1/2065, mandatory tender 1/1/2036, price
    # 97.308; interest each Jan 1 and Jul 1. Overdue interest bears the same
    # rate (pdf 23) and unpaid Class A interest builds up (pdf 34, 39).
    class_a="10590000", class_a_rate="7.125",
    class_a_discount="285082.80", class_a_reserve="Class A Debt Service Reserve Fund",
    # LOM pdf 15, 39: 75%. Coverage Test 1.05 (the 7/23/2025 supplement
    # corrected the memorandum's 1.00, pdf 14 and 40).
    class_b="12525000", share_pct=75, coverage_test="1.05",
    # LOM pdf 34 (Indenture 5.04(b), pdf 173): Class A interest, then the
    # Incentive Management Fee and the Project Administrator Fee, then Class
    # B current interest. (The senior statement, page 25, had put the
    # Administrator after both junior classes; the subordinate indenture
    # puts it ahead of Class B.) $75,000 growing 3% (pdf 16, 139) and the
    # manager's 1% (pdf 46), unpaid months carried forward (pdf 34).
    fee_label="Incentive management and Project Administrator fees", fee_annual=75000,
    fee_growth=3, fee_after="a", fee_revenue_pct="1",
    in_kind="Project Administrator Fee (Class B Bonds)",
    # Annual Issuer's Fee 3 bp of the bonds outstanding (pdf 123); the
    # projection charges it on the senior and both junior series (pdf 102).
    issuer_fee_pct=0.03, issuer_fee_basis="all_bonds",
    printed_fees=(range(4, 10), [132425, 137293, 142038, 146592, 150990, 155520, 160185,
                                 164991, 169941, 175039]),
    projection=Projection(
        page="Elliot LOM pdf 103", fit=4, years=range(4, 10),
        gpr=6155016, vacancy=345974, bad_debt=61550,
        other=[("Utility Reimbursements", 396853, "3"), ("Other Income", 319437, "3")],
        opex=2106976 - 161595,
        lines=[("Administrative Annual Fees", 32782, "3")],
        reserves=96160,
        revenue=[5601372, 6004329, 6247062, 6463783, 6657696, 6857427, 7063150, 7275045,
                 7493296, 7718095],
        noi=[3591274, 3879257, 4057264, 4208150, 4334986, 4465627, 4600188, 4738815,
             4881699, 5028873],
        issuer=[19222] + [19715] * 6 + [19684, 19556, 19419],
        investment=[54362] + [55598] * 9,
        excess=[1306606, 1542665, 1720672, 1871558, 1998394, 2129035, 2263595, 1976203,
                2112342, 2264268],
        acf=[979954, 1156999, 1290504, 1403668, 1498795, 1596776, 1697696, 1482152,
             1584257, 1698201],
        junior_interest=[737770] + [754538] * 9,
        dscr=["1.33", "1.53", "1.71", "1.86", "1.99", "2.12", "2.25", "1.96", "2.10", "2.25"],
    ),
)

EVERGREEN = Closing(
    name="Evergreen Heights", units=220, mgmt_pct="2.5",
    uses={
        # Bond Mortgage Loan Fund $59,767,188.04 + 2026 H-S Project Account $25,732,811.96
        "Acquisition (Senior + Subordinate Project Accounts)": "85500000.00",
        "Capital Expenditures": "1472802.00",
        "Property Tax Escrow": "694989.71",
        "2026 Series H-S-A Debt Service Reserve Fund": "1534000.00",
        "Working Capital Account": "1405139.55",
        "Operating Reserve Fund": "490016.24",
        "Project Administrator Fee": "1700000.00",
        "Project Administrator Fee (2026 Series H-S-B Bonds)": "9700000.00",
        "Costs of Issuance": "3425366.25",
    },
    os_total="105922313.75", senior="63875000", senior_rate="4.25",
    sinking=[], end_payoff="63875000",       # interest only to 9/1/2036, one maturity
    # LOM pdf 115: all-in 5.08% (0.83% over the coupon); the Conventional
    # Loan at 6.02%, interest only for the whole ten years.
    ce_fee_pct=0.83,
    conventional="1780000", conv_rate="6.02", conv_io=120, conv_years=30,
    # LOM pdf 2, 158: 8.00% to 3/1/2037 (no tender), price 98.265; interest
    # each Mar 1 and Sep 1. Overdue interest bears the rate (pdf 25).
    class_a="19175000", class_a_rate="8",
    class_a_discount="332686.25", class_a_reserve="2026 Series H-S-A Debt Service Reserve Fund",
    # LOM pdf 17: 85%; Coverage Test 1.05 (pdf 16, 43).
    class_b="21425000", share_pct=85, coverage_test="1.05",
    # LOM pdf 36: Class A interest, its reserve, its target amortization
    # (not entered: engine gap 2), then the Project Administrator's $275,000
    # growing 3% for ten years (pdf 19, 150), then H-S-B. No incentive fee.
    fee_label="Project Administrator fee", fee_annual=275000, fee_growth=3, fee_after="a",
    in_kind="Project Administrator Fee (2026 Series H-S-B Bonds)",
    # The greater of $5,000 and 5 bp of the bonds outstanding (pdf 374); the
    # projection's $52,238 is 5 bp of all three series (pdf 117).
    issuer_fee_pct=0.05, issuer_fee_basis="all_bonds", issuer_fee_bounds=(5000, None),
    # The fees row steps on fiscal years, the engine on loan anniversaries:
    # they agree from year 4.
    printed_fees=(range(4, 10), [275000, 295620, 279378, 300500, 309515, 318800, 328364,
                                 338215, 348362, 358813]),
    # LOM pdf 26-27, from 3/1/2027 to 9/1/2036.
    class_a_targets=[19155000, 19125000, 19090000, 19050000, 19005000, 18950000, 18885000,
                     18815000, 18735000, 18645000, 18550000, 18445000, 18330000, 18205000,
                     18075000, 17930000, 17780000, 17615000, 17445000, 17260000],
    projection=Projection(
        page="Evergreen LOM pdf 117", fit=2, years=range(2, 10),
        gpr=7372433, vacancy=442346, bad_debt=165880,
        other=[("Other Income", 898927, "3")],
        opex=2016579 - 191578,                   # property tax and insurance included
        lines=[("Administrative Fees", 25750, "3")],
        reserves=67672,
        revenue=[7276560, 7663134, 7893028, 8129819, 8373713, 8624925, 8883672, 9150183,
                 9424688, 9707429],
        noi=[5239142, 5500896, 5667490, 5839081, 6015821, 6197863, 6385366, 6578494,
             6777416, 6982305],
        issuer=[52238] * 10,
        investment=[103309] + [106261] * 9,
        excess=[2083556, 2255151, 2421745, 2593336, 2770076, 2952118, 3139621, 3332749,
                3531671, 3736560],
        acf=[1771023, 1916878, 2058483, 2204336, 2354565, 2509300, 2668678, 2832836,
             3001920, 3176076],
        junior_interest=[1490589, 1528600, 1522200, 1513400, 1502000, 1487800, 1471000,
                         1451200, 1428400, 1402400],
        dscr=["1.19", "1.25", "1.35", "1.46", "1.57", "1.69", "1.81", "1.95", "2.10", "2.26"],
    ),
)

PADDOCK = Closing(
    name="Paddock Club & Fairways", units=576, mgmt_pct="2.5",
    uses={
        # Project Account $59,834,006 + 2025 Project Account $22,915,994
        "Acquisition (Senior + Subordinate Project Accounts)": "82750000",
        "Capital Expenditures": "3002117",
        "Replacement Reserves": "514800",
        "Working Capital Expense Account": "750000",
        "Tax Escrow Account": "1009137",
        "Series 2025 Class A Debt Service Reserve Fund": "1221688",
        "Operating Reserve Fund": "920000",
        "Asset Manager Fee": "2000000",
        "Asset Manager Fee (Subordinate Bonds)": "4000000",
        "Financing Costs": "3662601",
    },
    os_total="99830342", senior="67000000", senior_rate="4.00",
    # Page 10: 9/1/2032 to 3/1/2035; the last $560,000 rides with the tender.
    sinking=[490000, 505000, 520000, 530000, 545000, 560000], end_payoff="63850000",
    # LOM pdf 107-109: all-in 4.99%, the footnote's Freddie guarantee 0.92%
    # plus servicing 0.07%; the Conventional Loan at 5.82%, interest only for
    # 7 years, then 30-year amortization.
    ce_fee_pct=0.99,
    conventional="1800000", conv_rate="5.82", conv_io=84, conv_years=30,
    # LOM pdf 2, 131: 6.875%, maturity 3/1/2065, mandatory tender 9/1/2035,
    # price 98.173. Overdue interest bears the rate (pdf 25).
    class_a="17770000", class_a_rate="6.875",
    class_a_discount="324658", class_a_reserve="Series 2025 Class A Debt Service Reserve Fund",
    # LOM pdf 16-17, 42: 75%; Coverage Test 1.00 (pdf 16, 43).
    class_b="13585000", share_pct=75, coverage_test="1.00",
    # LOM pdf 35-36, 144-145: Class A interest, Class B current interest,
    # then the Managing Member, incentive and asset manager fees. The asset
    # manager's $75,000 a project, fixed (pdf 18, 119), and the manager's 1%
    # (pdf 49) are entered; the Managing Member Fee is not (engine gap 7).
    fee_label="Asset manager and incentive fees", fee_annual=150000, fee_growth=0,
    fee_after="b", fee_revenue_pct="1",
    in_kind="Asset Manager Fee (Subordinate Bonds)",
    # The greater of $500 and 1.5 bp, never over $10,000 (pdf 119); the
    # projection charges the $10,000 (pdf 110).
    issuer_fee_pct=0.015, issuer_fee_bounds=(500, 10000),
    projection=Projection(
        page="Paddock LOM pdf 110", fit=3, years=range(3, 10),
        gpr=8847472, vacancy=530848, bad_debt=88475,
        other=[("Utility Reimbursements", 530701, "3"), ("Other Income", 1140089, "3")],
        opex=3935054 - 247473,
        lines=[("Administrative Fees", 53045, "3")],
        reserves=152770,
        revenue=[9042718, 9590207, 9898939, 10195907, 10501784, 10816838, 11141343,
                 11475583, 11819851, 12174446],
        noi=[5251052, 5560456, 5748070, 5920812, 6098736, 6281999, 6470759, 6665181,
             6865437, 7071700],
        issuer=[10000] * 10,
        investment=[93223] + [96162] * 9,
        excess=[2001573, 2208558, 2396172, 2568914, 2746838, 2930100, 3118860, 2308255,
                2503909, 2708191],
        acf=[1501179, 1656419, 1797129, 1926685, 2060129, 2197575, 2339145, 1731191,
             1877932, 2031143],
        junior_interest=[1184358] + [1221688] * 9,
        dscr=["1.27", "1.36", "1.47", "1.58", "1.69", "1.80", "1.91", "1.42", "1.54", "1.66"],
    ),
)

CLIPPER = Closing(
    # Sources and uses pdf p.26; sinking fund p.17 (senior statement).
    name="Clipper Cove", units=384, mgmt_pct="2.5",
    uses={
        # Project Account $46,346,297.50 + 2026 Project Account $18,653,702.50
        "Acquisition (Senior + Subordinate Project Accounts)": "65000000.00",
        "Capital Expenditures": "5241600.00",
        "Working Capital Account": "1224651.75",
        "PILOT Escrow": "53599.78",
        "Class A Debt Service Reserve Fund": "1143750.00",
        "Operating Reserve Fund": "627208.25",
        "Project Administrator Fee": "1500000.00",
        "Project Administrator Fee Subordinate Series 2026 Class B Bonds": "7000000.00",
        "Financing Costs": "3221502.72",
    },
    os_total="85012312.50", senior="53250000", senior_rate="4.00",
    # 11/1/2034 to 11/1/2035; the rest is the balloon at maturity 5/1/2036,
    # half a year after the last of them (months 102, 108, 114; the sale is
    # month 120). The memorandum's projection pays the first two in year 9.
    sinking=[395000, 405000, 415000], end_payoff="52035000", sinking_gap=1,
    # LOM pdf 105: all-in 4.93% (0.93% over the coupon); the Conventional
    # Loan at 5.59%, interest only for 8 years, then 30-year amortization.
    ce_fee_pct=0.93,
    conventional="1813000", conv_rate="5.59", conv_io=96, conv_years=30,
    # LOM pdf 2: 7.50% to 11/1/2036 (no tender), price 98.225; interest each
    # May 1 and Nov 1. Unpaid interest builds up (pdf 33).
    class_a="15250000", class_a_rate="7.5",
    class_a_discount="270687.50", class_a_reserve="Class A Debt Service Reserve Fund",
    # LOM pdf 15: 85% (was ASSUMED 75% before the memorandum); Coverage Test
    # 1.05 (pdf 14, 39).
    class_b="14970000", share_pct=85, coverage_test="1.05",
    # LOM pdf 33: Class A interest, its reserve, its target amortization (not
    # entered: engine gap 2), then the Incentive Management Fee (0.5% of
    # gross receipts, pdf 46) and the Project Administrator's $200,000
    # growing 3% (pdf 16, 43), then Class B. (The senior statement's page 28
    # had put the Administrator after both junior classes.)
    fee_label="Incentive management and Project Administrator fees", fee_annual=200000,
    fee_growth=3, fee_after="a", fee_revenue_pct="0.5",
    in_kind="Project Administrator Fee Subordinate Series 2026 Class B Bonds",
    # The issuer's 3 bp (Indenture, pdf 125) is inside the projection's one
    # "Administrative Fees (Bond Issuer, Trustee, Rebate Analyst, etc.)" row,
    # which grows 3%: entered as that row, not again as a loan fee.
    printed_fees=(range(5, 10), [235984, 243890, 251728, 259489, 267308, 275321, 283575,
                                 292077, 300833, 309852]),
    # LOM pdf 27, from 11/1/2026 to 5/1/2036.
    class_a_targets=[15250000, 15250000, 15190000, 15110000, 15025000, 14925000, 14820000,
                     14705000, 14585000, 14450000, 14315000, 14165000, 14010000, 13845000,
                     13675000, 13490000, 13375000, 13250000, 13120000, 12950000],
    projection=Projection(
        page="Clipper LOM pdf 107", fit=5, years=range(5, 10),
        gpr=8587244, vacancy=429362, bad_debt=171745,
        # Other Income grows 2.224% a year from year 5 (the printed dollars).
        other=[("Utility Reimbursement", 310888, "3"), ("Other Income", 144153, "2.224")],
        opex=2861686 - 211029 - 271392,
        lines=[("Administrative Fees (Bond Issuer, Trustee, Rebate Analyst)", 69295, "3"),
               ("PILOT Payments", 271392, "6")],     # 6% a year (pdf 105)
        reserves=129659,
        revenue=[6904647, 7577937, 7909583, 8188649, 8441179, 8693296, 8952951, 9220370,
                 9495786, 9779438],
        noi=[4330753, 4801188, 5040088, 5224778, 5380539, 5532723, 5688959, 5849340,
             6013958, 6303968],
        issuer=[0] * 10,                          # inside Administrative Fees
        investment=[81530] + [84829] * 9,
        excess=[1791745, 2159445, 2398345, 2583035, 2738797, 2890980, 3047217, 3207597,
                2558539, 2843482],
        acf=[1522983, 1835529, 2038593, 2195580, 2327977, 2457333, 2590134, 2726458,
             2174758, 2416960],
        junior_interest=[1099271, 1141500, 1130063, 1115438, 1098375, 1078688, 1056563,
                         1032000, 1007438, 988875],
        dscr=["1.39", "1.61", "1.80", "1.97", "2.12", "2.28", "2.45", "2.64", "2.16", "2.44"],
    ),
)


def _senior_carry(c: Closing) -> dict:
    rate = float(c.senior_rate)
    if not c.sinking:
        return {"schedule": [{"label": "Interest only", "carry_type": "io_only",
                              "duration": {"type": "remainder"}, "rate_pct": rate}],
                "payments": {"interest_every_months": 6}}
    par = D(c.senior)
    return {
        "schedule": [
            {"label": "Interest only", "carry_type": "io_only",
             # Until the first sinking fund date: the last payments are half a
             # year apart and end with the ten years.
             "duration": {"type": "months", "months": 120 - 6 * (len(c.sinking) + c.sinking_gap)},
             "rate_pct": rate},
            {"label": "Sinking fund", "carry_type": "pi", "duration": {"type": "remainder"},
             # The bonds run to 2067 / 2062: the schedule ends long after the
             # ten years, so what is left is paid off when they end.
             "rate_pct": rate, "amort_term_years": 30},
        ],
        "payments": {
            "interest_every_months": 6, "principal_every_months": 6,
            "amortization": "custom",
            "principal_schedule_pct": [float(D(x) / par * 100) for x in c.sinking],
            "principal_round_to": "5000",
        },
    }


async def _seed(session: AsyncSession, c: Closing) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name=f"{c.name} rebuild")
    dm, inputs, income, opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(
        select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    dm.project_type = ProjectType.acquisition
    inputs.debt_types = ["permanent_debt"]
    inputs.operation_reserve_sizing = "fixed"     # the reserves are the statement's
    inputs.operation_reserve_fixed_amount = D("0")
    inputs.mgmt_fee_pct = D(c.mgmt_pct)
    # The memorandum's projection (nonprofit owner: no property tax line
    # beyond what the projection prints).
    enter_projection(session, project.id, inputs, income, opex, c.units, c.projection)

    issuer = []
    if c.issuer_fee_pct is not None:
        floor, cap = c.issuer_fee_bounds or (None, None)
        issuer = [{"label": "Issuer fee", "rate_pct": c.issuer_fee_pct,
                   "basis": c.issuer_fee_basis, "counts_in_coverage": True,
                   **({"min_annual": floor} if floor is not None else {}),
                   **({"max_annual": cap} if cap is not None else {})}]
    senior = _loan(
        dm.id, "Senior Credit Enhanced Bonds", 1, D(c.senior), D(c.senior_rate),
        amort_term_years=30,
        tax_status="tax_exempt", financing_group="Freddie Mac",
        stack_tests={"taxable_share_max_pct": 25, "combined_dscr_min": 1.10,
                     "combined_ltv_max_pct": 100},
        annual_fees=[
            {"label": "Credit enhancement and servicing", "rate_pct": c.ce_fee_pct,
             "basis": "outstanding", "counts_in_coverage": True},
            *issuer,
        ],
        carry=_senior_carry(c),
    )
    conventional = _loan(
        dm.id, "Conventional Loan (taxable)", 2, D(c.conventional), D(c.conv_rate),
        amort_term_years=c.conv_years, tax_status="taxable", financing_group="Freddie Mac",
        carry=loan_carry(D(c.conv_rate), c.conv_io, c.conv_years),
    )
    pool = {"share_pct": c.share_pct, "share_of": "pool"}
    # Every indenture carries an unpaid fee installment into later months.
    fee = {"label": c.fee_label, "annual_amount": c.fee_annual, "growth_pct": c.fee_growth,
           "cumulative": True}
    if c.fee_growth:
        fee["growth_years"] = 10
    if D(c.fee_revenue_pct):
        fee["revenue_pct"] = float(c.fee_revenue_pct)
    behind = {k: ({"fee_after": fee} if c.fee_after == k else {}) for k in ("a", "b")}
    par_a = D(c.class_a)
    # Unpaid interest on both classes builds up and itself bears interest.
    class_a = _loan(
        dm.id, "Subordinate Class A", 3, par_a, D(c.class_a_rate), carry={"carry_type": "pi"},
        issue_price_pct=float(100 - D(c.class_a_discount) / par_a * 100),
        leftover_cash={**pool, "pays": "interest", "compounds": True, **behind["a"]},
    )
    # The sponsor's class is left for the app to size: whatever the costs
    # still need once the other pieces are in.
    class_b = _loan(dm.id, "Subordinate Class B", 4, 0, CLASS_B_RATE, carry={"carry_type": "pi"},
                    leftover_cash={**pool, "compounds": True, **behind["b"]})
    class_b.source.pop("amount")
    class_b.source.update({"auto_size": True, "binding_constraint": "gap_fill"})
    equity = CapitalModule(
        scenario_id=dm.id, label="Owner", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    loans = [senior, conventional, class_a, class_b]
    session.add_all([*loans, equity])
    for label, amount in c.uses.items():
        session.add(UseLine(
            project_id=project.id, label=label, amount=D(amount), phase="acquisition",
            cost_category="acquisition" if label.startswith("Acquisition") else "soft",
        ))
    await session.flush()
    for m in loans:
        session.add(CapitalModuleProject(
            capital_module_id=m.id, project_id=project.id,
            amount=D(str(m.source.get("amount") or 0)), auto_size=m is class_b))
    session.add(CapitalModuleProject(capital_module_id=equity.id, project_id=project.id,
                                     amount=D("0"), auto_size=True))
    await session.flush()
    ids = {"dm": dm.id, "project": project.id, "equity": equity.id,
           **{k: m.id for k, m in zip(("senior", "conv", "a", "b"), loans, strict=True)}}
    await compute_cash_flows(dm.id, session)
    await compute_waterfall(dm.id, session)
    await session.commit()
    session.expire_all()
    return ids


def _senior_years(c: Closing) -> list[Decimal]:
    """The senior bonds' payments by bond year, from the statement's terms:
    interest each half year on what is outstanding, the sinking fund
    payments in the last years, the rest owed when the ten years end."""
    half = D(c.senior_rate) / 100 / 2
    owed = D(c.senior)
    years = []
    principal = ([D(0)] * (20 - len(c.sinking) - c.sinking_gap) + [D(x) for x in c.sinking]
                 + [D(0)] * c.sinking_gap)
    for y in range(10):
        total = D(0)
        for k in (2 * y, 2 * y + 1):
            total += owed * half + principal[k]
            owed -= principal[k]
        years.append(total.quantize(CENT))
    assert owed == D(c.end_payoff)
    return years


def _target_interest(c: Closing, year: int) -> Decimal:
    """Class A interest in bond year ``year`` (2 to 10) as the memorandum's
    schedule leaves it: each half year on the Target Outstanding Balance
    after the date that opens it."""
    t = c.class_a_targets
    return D(c.class_a_rate) / 200 * (t[2 * year - 3] + t[2 * year - 2])


async def _check(session: AsyncSession, c: Closing) -> None:
    ids = await _seed(session, c)
    dm_id = ids["dm"]
    oid_label = f"Subordinate Class A{OID_LABEL_SUFFIX}"

    # ── Sources and uses, to the cent ───────────────────────────────────────
    by_label = {u.label: D(str(u.amount)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == ids["project"]))).scalars()}
    # The app added one use of its own: the Class A discount.
    assert set(by_label) == {*c.uses, oid_label}
    for label, amount in c.uses.items():
        assert by_label[label] == D(amount), label
    assert abs(by_label[oid_label] - D(c.class_a_discount)) < CENT
    par_total = D(c.senior) + D(c.conventional) + D(c.class_a) + D(c.class_b)
    total_uses = sum(by_label.values(), D("0"))
    printed_uses = sum((D(x) for x in c.uses.values()), D("0"))
    # (Paddock's printed uses foot one dollar over its printed sources.)
    assert abs(printed_uses - D(c.os_total)) <= 1
    assert abs(total_uses - by_label[oid_label] - printed_uses) < CENT

    # Class B comes out at the statement's par (Paddock: one dollar over, its
    # uses' footing), and the owner puts in nothing.
    b = await session.get(CapitalModule, ids["b"])
    assert abs(D(str(b.source["amount"])) - D(c.class_b) - (printed_uses - D(c.os_total))) < CENT
    owner = await session.get(CapitalModule, ids["equity"])
    assert D(str(owner.source.get("amount") or 0)) == D("0")
    srcs = (await session.execute(select(CapitalModuleProject).where(
        CapitalModuleProject.project_id == ids["project"]))).scalars().all()
    assert abs(sum((D(str(x.amount)) for x in srcs), D("0")) - total_uses) < CENT
    assert abs(total_uses - par_total - (printed_uses - D(c.os_total))) < CENT
    # Part of Class B is paper issued for the purchase rights: a use of the
    # same dollars, so the cash it brings is the rest.
    assert D(c.uses[c.in_kind]) < D(c.class_b)

    # ── Structure ───────────────────────────────────────────────────────────
    senior_mod = await session.get(CapitalModule, ids["senior"])
    stack = senior_mod.source["stack_test_result"]
    group = D(c.senior) + D(c.conventional)
    assert D(stack["group_amount"]) == group and D(stack["taxable_amount"]) == D(c.conventional)
    assert stack["taxable_ok"] is True                       # far under Freddie's 25%
    assert [(r["label"], r["role"]) for r in stack["rows"]] == [
        ("Senior Credit Enhanced Bonds", "tested"),
        ("Conventional Loan (taxable)", "group"),
        ("Subordinate Class A", "leftover_cash"),
        ("Subordinate Class B", "leftover_cash"),
    ]
    bonds = D(c.senior) + D(c.class_a) + D(c.class_b)
    assert D("0.59") < D(c.senior) / bonds < D("0.69")       # the precedents' range
    # The Class A reserve is exactly one year of interest at the printed coupon.
    # (Paddock prints it to the dollar: $1,221,687.50 as $1,221,688.)
    assert abs(D(c.class_a) * D(c.class_a_rate) / 100 - D(c.uses[c.class_a_reserve])) <= D("0.50")

    # ── The senior bonds' payments, by bond year ────────────────────────────
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    # Bond years run from the month after closing (FOLLOWUPS 324 ruling 1);
    # the sale ends month 120 (ruling 2).
    assert [r.period for r in rows if r.period_type == PeriodType.exit] == [120]
    items = (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == dm_id))).scalars().all()

    def _series(label: str) -> dict[int, Decimal]:
        return {i.period: D(str(i.net_amount)) for i in items if i.label == label}

    def conv(p: int) -> Decimal:
        return loan_payment(D(c.conventional), D(c.conv_rate), c.conv_io, c.conv_years, p)

    both = _series(DEBT_SERVICE_LINE_LABEL)
    got = [sum((both.get(p, D(0)) - conv(p) for p in range(12 * k + 1, 12 * k + 13)), D("0")).quantize(CENT)
           for k in range(10)]
    want = _senior_years(c)
    assert [abs(g - w) < D("0.05") for g, w in zip(got, want, strict=True)] == [True] * 10, (got[7:], want[7:])
    assert _series("Loan Payoff Balance — Senior Credit Enhanced Bonds")[120] == D(c.end_payoff)

    # ── "Available Cash Flow": the share, and who is paid from it ───────────
    paid = {k: await _paid(session, dm_id, ids[k]) for k in ("a", "b", "equity")}
    holder = await session.get(CapitalModule, ids[c.fee_after])
    fee_years = [D(x) for x in (holder.source.get("leftover_cash_fee_paid") or {}).get("by_year", [])]
    income = {y: by_year(rows, "effective_gross_income", y) for y in range(1, 11)}
    a_month = (D(c.class_a) * D(c.class_a_rate) / 100 / 12).quantize(CENT, rounding=ROUND_HALF_UP)
    by_period = {r.period: r for r in rows}
    share = D(c.share_pct) / 100
    pct = D(c.fee_revenue_pct) / 100
    # Year 10 ends with the sale month (FOLLOWUPS 324 ruling 2), where the
    # payoffs and what built up are paid from the sale: years 2 to 9 here.
    for year in range(2, 10):
        months = range(12 * (year - 1) + 1, 12 * year + 1)
        left = sum((D(str(by_period[p].net_cash_flow)) for p in months), D("0"))
        juniors = sum((paid["a"].get(p, 0) + paid["b"].get(p, 0) for p in months), D("0"))
        fee = fee_years[year - 1] if year - 1 < len(fee_years) else D("0")
        # Never more than the share of what is left; the owner keeps the rest.
        assert abs(juniors + fee - left * share) < 1, (c.name, year)
        assert abs(sum((paid["equity"].get(p, 0) for p in months), D("0")) - left * (1 - share)) < 1
    for p in range(13, 120):
        # Class A is paid its interest, and only its interest, every month.
        assert paid["a"].get(p, 0) == a_month, (c.name, p)
    if c.fee_after == "a":
        # The fees are paid in full behind Class A: the fixed fee growing
        # yearly, and the manager's percent of each month's income (the
        # record is in whole dollars). What the early months cannot pay is
        # carried forward (the indentures carry unpaid installments into
        # later months) and never paid ahead: Evergreen's year 1 falls
        # $119,925 short, as its projection's does, and is whole by year 3.
        def due(year: int) -> Decimal:
            fixed = (D(c.fee_annual) * (1 + D(c.fee_growth) / 100) ** (year - 1)).quantize(D("1"))
            return fixed + income[year] * pct

        owed = D(0)
        for year in range(1, 11):
            owed += due(year) - fee_years[year - 1]
            assert owed >= -year, (c.name, year)
            if year >= 3:
                assert abs(owed) <= 3, (c.name, year)
    else:
        # Behind Class B the fees get what the share has left, never more
        # than the fixed fee plus the percent of the year's income. (At the
        # printed figures Class B takes the whole share: the fees get nothing
        # until the sale, as the indenture's order allows.)
        for year in range(1, 10):
            assert D(0) <= fee_years[year - 1] <= D(c.fee_annual) + income[year] * pct + 1
    if c.issuer_fee_bounds and c.issuer_fee_bounds[1]:
        # Paddock: 1.5 bp of $67,000,000 is $10,050 a year: the cap holds it to $10,000.
        issuer = _series("Senior Credit Enhanced Bonds — Issuer fee")
        assert abs(abs(sum((issuer.get(p, D(0)) for p in range(1, 13)), D("0"))) - 10000) < CENT
    # At the sale Class A gets its par back with that month's interest.
    assert paid["a"][120] == D(c.class_a) + a_month

    # ── The memorandum's projection, read back ──────────────────────────────
    pr = c.projection
    check_projection(pr, rows, share)
    a_year = 12 * a_month
    for year in range(2, 10):
        # The Coverage Test: Available Cash Flow over the year's Class A
        # interest (here without the reserves' earnings, engine gap 1).
        acf = share * by_year(rows, "net_cash_flow", year)
        assert acf / a_year >= D(c.coverage_test), (c.name, year)
        if c.class_a_targets:
            # The printed interest is the target schedule's; the engine pays
            # interest on the full par (engine gap 2).
            assert abs(_target_interest(c, year) - pr.junior_interest[year - 1]) <= 1, (c.name, year)
            assert a_year > pr.junior_interest[year - 1]
        else:
            assert abs(a_year - pr.junior_interest[year - 1]) <= 1, (c.name, year)
    if c.printed_fees:
        years, row = c.printed_fees
        for year in years:
            assert abs(fee_years[year - 1] - row[year - 1]) <= 5, (c.name, year)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_elliot_baymeadows_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, ELLIOT)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_evergreen_heights_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, EVERGREEN)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_paddock_club_and_fairways_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, PADDOCK)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_clipper_cove_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, CLIPPER)
