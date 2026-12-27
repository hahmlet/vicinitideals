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

The junior papers' own rules, entered since FOLLOWUPS 401 (each an opt-in
setting on the junior loan, ``app/engines/equity_flows.py``):

1. Investment earnings on the debt service and operating reserves (each
   memorandum's "Investment Earnings" row, at its projection's rate) are in
   the cash the share is taken of, as the projections count them, and the
   reserves come back at the end (Elliot's $1,235,503.27, which the
   memorandum redeems as $1,235,000 of Class A; Clipper $1,770,000, Paddock
   $2,140,000, Evergreen $2,020,000 of its year-10 $2,375,000). With them the
   printed coverage ratios match from each projection's steady years (year
   9: Elliot 2.10x, Evergreen 2.10x, Clipper 2.16x, Paddock 1.54x), where the
   engine read 0.06x low before (Elliot 2.04x, Paddock 1.48x), and more with
   the target paydown missing too (Evergreen 1.90x, Clipper 1.84x).
2. Class A's target paydown (Clipper, Evergreen) from Available Cash Flow
   ahead of the fees and Class B: Class A's interest falls as printed
   (Clipper $1,141,500 in year 2 to $1,007,438 in year 9) and its balance
   is the Target Outstanding Balance on each date ($13,250,000 after year 9).
3. Class B's current interest capped at 7% (plus 7% on deferred interest)
   while it accrues 10%, the excess to the Surplus Fund, which redeems Class
   A, then Class B. Never binds at these figures (each Class B is paid less
   than 7%).
4. Overdue Class A interest at the Default Rate, the coupon plus 2%
   (Clipper; the others' bodies print "the rate borne", entered as that).
5. Paddock's three fees behind Class B in the printed order (the Managing
   Member's $55,296 growing 3%, the manager's 1%, the asset manager's
   $150,000), and its $50-a-unit Capital Expense deposit ahead of Class A:
   Class B's payments from Available Cash Flow match the print ($544,887 in
   year 3, $1,083,069 in year 7).

Still different from the print, on purpose: the projections pay Class B
and the fees partly out of the borrower's own share (Elliot's 25%, Paddock's
25%, Evergreen's 15% in years 1-2); the indentures pay them from Available
Cash Flow, as entered (so Elliot's printed Class B, $970,428 in year 4, is
$502,539 here, and Paddock's fees get nothing before the sale; a fee can be
paid from the owner's part since FOLLOWUPS 405b, as the Crenshaw rebuild's
second test does). Evergreen's fees and Class B agree with the print from
year 4, on loan years; a fee stepping each January 1 (FOLLOWUPS 405b) moves
them away from it (``test_evergreen_fee_on_calendar_years_...``).

Since FOLLOWUPS 405b the senior loan's coverage counts the reserves'
earnings, as the projections' senior coverage does: Paddock's printed
Senior DSCR (1.69x in year 3 to 1.56x in year 9) is read back.

Not entered either: the incentive fee's $2,500 a month floor with the
management fee (Elliot, Clipper, Paddock), which never binds at these rents.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import DEBT_SERVICE_LINE_LABEL
from app.engines.cashflow import (
    HELD_RESERVES_RELEASE_SUFFIX,
    OID_LABEL_SUFFIX,
    compute_cash_flows,
)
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
    junior_months,
    loan_carry,
    loan_payment,
)

D = Decimal
CENT = D("0.01")
# Every Class B memorandum prints 10% on the original principal, deferred
# interest bearing 10% (Elliot LOM pdf 29, 147; Clipper pdf 28, 149;
# Evergreen pdf 30, 159; Paddock pdf 31, 131).
CLASS_B_RATE = D("10")
# ... paid currently at 7% on principal plus deferred interest, the rest
# deferred to the sale (Elliot pdf 30, 127; Clipper pdf 28-29; Evergreen
# pdf 30, 139; Paddock pdf 31, 121).
CLASS_B_CURRENT = 7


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
    # The reserves the junior indenture holds (use labels), what the
    # projection says they earn, and what the projection redeems Class A
    # with when they are released at the end (in $5,000 units).
    held: tuple[str, ...] = ()
    earnings_pct: str = "0"
    release_printed: int = 0
    overdue_spread: int = 0      # overdue Class A interest at the coupon plus this
    fees_b: list[dict] | None = None   # several fees behind Class B, in order
    deposit: dict | None = None  # a deposit ahead of Class A
    printed_class_b: tuple[range, list[int]] | None = None   # Class B paid from the share, years read
    printed_class_a: tuple[int, int] | None = None   # (year, Class A outstanding at its end)
    # FOLLOWUPS 405b: the closing date (the deal's start), the fee stepping
    # each January 1 rather than on the loan's anniversary, and the printed
    # senior coverage ((NOI + investment earnings) / senior debt service).
    closing_date: str | None = None
    fee_calendar_steps: bool = False
    senior_dscr: list[str] | None = None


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
    # LOM pdf 40, 101-103: the DSRF and the Operating Reserve at the
    # projection's 4.50% ($55,598 a year), released at the tender to
    # redeem $1,235,000 of Class A.
    held=("Class A Debt Service Reserve Fund", "Operating Reserve Fund"),
    earnings_pct="4.5", release_printed=1235000,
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
    printed_class_a=(9, 17615000),
    # Delivered 9/11/2026: the deal's start, so a fee can step on calendar
    # years (FOLLOWUPS 405b; the rebuild keeps the loan years, see below).
    closing_date="2026-09-11",
    # Class B Interest Paid Current (pdf 117), once the fee's fiscal-year
    # steps line up with the engine's loan years (year 4).
    printed_class_b=(range(4, 10), [0, 33900, 144535, 255436, 373050, 502700, 629313, 768421,
                                    910158, 1059864]),
    # LOM pdf 43, 115-117: the DSRF and the Operating Reserve at 5.25%
    # ($106,261 a year); the year-10 redemption of $2,375,000 is the
    # $355,000 target plus $2,020,000 of the released reserves.
    held=("2026 Series H-S-A Debt Service Reserve Fund", "Operating Reserve Fund"),
    earnings_pct="5.25", release_printed=2020000,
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
    # ... in that order: the Managing Member's $55,296 growing 3% each year
    # (pdf 126), the manager's 1% (pdf 49), the asset manager's $150,000.
    # Unpaid months carry forward (pdf 36).
    fees_b=[
        {"label": "Managing Member Fee", "annual_amount": 55296, "growth_pct": 3,
         "cumulative": True},
        {"label": "Incentive Management Fee", "revenue_pct": 1, "cumulative": True},
        {"label": "Asset Manager Fee", "annual_amount": 150000, "cumulative": True},
    ],
    # Revenue Fund clause 1 (pdf 35, 120): the Capital Expense Account's $50
    # a unit, growing 3%, ahead of Class A interest, carried forward.
    deposit={"label": "Capital Expense Account deposit", "annual_amount": 50 * 576,
             "growth_pct": 3, "cumulative": True},
    # B-4 (pdf 110): Class B gets the rest of Available Cash Flow.
    printed_class_b=(range(3, 10), [288021, 405067, 544887, 673527, 806027, 942501, 1083069,
                                    474083, 619761, 771878]),
    # pdf 42, 107, 110: both reserves at the 4.49% GIC ($96,162 a year),
    # released at the tender to redeem $2,140,000 of Class A.
    held=("Series 2025 Class A Debt Service Reserve Fund", "Operating Reserve Fund"),
    earnings_pct="4.49", release_printed=2140000,
    in_kind="Asset Manager Fee (Subordinate Bonds)",
    # The greater of $500 and 1.5 bp, never over $10,000 (pdf 119); the
    # projection charges the $10,000 (pdf 110).
    issuer_fee_pct=0.015, issuer_fee_bounds=(500, 10000),
    # pdf 110: (NOI + investment earnings) / (the senior interest all-in, its
    # sinking fund and the Conventional Loan).
    senior_dscr=["1.60", "1.64", "1.69", "1.75", "1.80", "1.85", "1.90", "1.52", "1.56", "1.61"],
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
    printed_class_a=(9, 13250000),
    # Class B paid current (pdf 107), after Class A's interest, its target
    # paydown and the fees.
    printed_class_b=(range(5, 10), [187728, 310139, 471803, 600654, 707294, 818324, 929996,
                                    1047381, 626488, 818233]),
    # Overdue interest "at the Default Rate" (pdf 24), the coupon plus 2% (pdf 130).
    overdue_spread=2,
    # pdf 39, 105-107: the DSRF and the Operating Reserve at the 4.79% GIC
    # ($84,829 a year), released to redeem $1,770,000 of Class A in year 10.
    held=("Class A Debt Service Reserve Fund", "Operating Reserve Fund"),
    earnings_pct="4.79", release_printed=1770000,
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
    if c.closing_date:
        inputs.milestone_dates = {"acquisition_start": c.closing_date}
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
        # Its coverage laid out by bond year (the projections' Senior DSCR).
        dscr_test="every_year",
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
    if c.fee_calendar_steps:
        fee["steps_on"] = "calendar_year"
    behind = {k: ({"fee_after": c.fees_b or fee} if c.fee_after == k else {}) for k in ("a", "b")}
    par_a = D(c.class_a)
    # The junior papers' own rules (FOLLOWUPS 401), each as printed: the
    # reserves' earnings and their release, the target paydown, overdue
    # interest at the Default Rate, the deposit ahead of Class A; the
    # Surplus Fund redeems Class A, then Class B.
    rules_a: dict = {"redeemed_from_surplus": True, "reserves": {
        "amount": str(sum((D(c.uses[k]) for k in c.held), D("0"))),
        "earnings_rate_pct": float(c.earnings_pct), "released_at_payoff": True,
        # The projections' senior coverage counts the earnings (FOLLOWUPS 405b).
        "counts_in_senior_coverage": True}}
    if c.class_a_targets:
        rules_a["target_balances"] = {"every_months": 6, "first_month": 6,
                                      "balances": c.class_a_targets}
    if c.overdue_spread:
        rules_a["overdue_spread_pct"] = c.overdue_spread
    if c.deposit:
        rules_a["deposit_before"] = c.deposit
    # Unpaid interest on both classes builds up and itself bears interest.
    class_a = _loan(
        dm.id, "Subordinate Class A", 3, par_a, D(c.class_a_rate), carry={"carry_type": "pi"},
        issue_price_pct=float(100 - D(c.class_a_discount) / par_a * 100),
        leftover_cash={**pool, "pays": "interest", "compounds": True, **behind["a"], **rules_a},
    )
    # The sponsor's class is left for the app to size: whatever the costs
    # still need once the other pieces are in.
    class_b = _loan(dm.id, "Subordinate Class B", 4, 0, CLASS_B_RATE, carry={"carry_type": "pi"},
                    leftover_cash={**pool, "compounds": True, **behind["b"],
                                   "current_rate_pct": CLASS_B_CURRENT,
                                   "redeemed_from_surplus": True})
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
    a_mod = await session.get(CapitalModule, ids["a"])
    deposit_years = [D(x) for x in (a_mod.source.get("leftover_cash_deposit_paid") or {}).get(
        "by_year", [])]
    income = {y: by_year(rows, "effective_gross_income", y) for y in range(1, 11)}
    a_month = (D(c.class_a) * D(c.class_a_rate) / 100 / 12).quantize(CENT, rounding=ROUND_HALF_UP)
    by_period = {r.period: r for r in rows}
    share = D(c.share_pct) / 100
    pct = D(c.fee_revenue_pct) / 100

    def year_of(values: list[Decimal], year: int) -> Decimal:
        return values[year - 1] if year - 1 < len(values) else D("0")

    # Year 10 ends with the sale month (FOLLOWUPS 324 ruling 2), where the
    # payoffs and what built up are paid from the sale: years 2 to 9 here.
    for year in range(2, 10):
        months = range(12 * (year - 1) + 1, 12 * year + 1)
        left = sum((D(str(by_period[p].net_cash_flow)) for p in months), D("0"))
        juniors = sum((paid["a"].get(p, 0) + paid["b"].get(p, 0) for p in months), D("0"))
        taken = juniors + year_of(fee_years, year) + year_of(deposit_years, year)
        # Never more than the share of what is left (the reserves' earnings
        # included); the owner keeps the rest.
        assert abs(taken - left * share) < 1, (c.name, year)
        assert abs(sum((paid["equity"].get(p, 0) for p in months), D("0")) - left * (1 - share)) < 1

    # Class A month by month, replayed from the levered series (which pays
    # the juniors as the waterfall does): interest charged, and principal.
    modules = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id))).scalars().all()
    replay = junior_months(modules, [D(str(r.net_cash_flow)) for r in rows], D("0"), 119)
    a_interest = {y: sum((replay[p][0][0] for p in range(12 * (y - 1) + 1, 12 * y + 1)), D("0"))
                  for y in range(1, 10)}
    a_owed = {y: replay[12 * y][0][1] for y in range(1, 10)}
    for p in range(13, 120):
        if not c.class_a_targets:
            # Class A is paid its interest, and only its interest, every month.
            assert paid["a"].get(p, 0) == a_month, (c.name, p)
    if c.class_a_targets:
        # Paid down to the target balance on each date from cash, interest
        # then on the lower balance (FOLLOWUPS 401 rule 2): year 2's interest
        # 3.75% x (15,250,000 + 15,190,000) = 1,141,500 at Clipper, falling to
        # 1,007,438 in year 9 as printed.
        t = c.class_a_targets
        for year in range(2, 10):
            assert abs(a_interest[year] - _target_interest(c, year)) <= 1, (c.name, year)
            assert abs(a_interest[year] - c.projection.junior_interest[year - 1]) <= 1, (c.name, year)
            assert a_owed[year] == t[2 * year - 1], (c.name, year)
        year, balance = c.printed_class_a
        assert a_owed[year] == balance
    else:
        for year in range(2, 10):
            assert abs(a_interest[year] - c.projection.junior_interest[year - 1]) <= 1, (c.name, year)
            assert a_owed[year] == D(c.class_a)
    if c.fee_after == "a":
        # The fees are paid in full behind Class A: the fixed fee growing
        # yearly, and the manager's percent of each month's income (the
        # record is in whole dollars). What the early months cannot pay is
        # carried forward (the indentures carry unpaid installments into
        # later months) and never paid ahead: Evergreen's year 1 falls short
        # behind Class A's interest and target paydown, as its projection's
        # does (it pays $44,566 from the borrower's 15%), and is whole by year 3.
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
        # Behind Class B the three fees get what the share has left, never
        # more than they are owed. (At the printed figures Class B takes the
        # whole share: the fees get nothing until the sale, as the
        # indenture's order allows; the projection pays them from the
        # borrower's 25%.)
        for year in range(1, 10):
            assert year_of(fee_years, year) == 0, (c.name, year)
        record = holder.source["leftover_cash_fee_paid"]
        assert [f["label"] for f in record["by_fee"]] == [f["label"] for f in c.fees_b]
    if c.deposit:
        # Paddock's Capital Expense deposit, $50 a unit growing 3%, ahead of
        # Class A (B-4: 28,800, 29,664, 30,554, ...).
        for year in range(1, 10):
            want = (D(c.deposit["annual_amount"]) * D("1.03") ** (year - 1)).quantize(D("1"))
            assert abs(deposit_years[year - 1] - want) <= 1, (c.name, year)
    if c.printed_class_b:
        # Class B gets the rest of Available Cash Flow, as printed: the
        # reserves' earnings in it; whatever is ahead of it (a deposit,
        # Class A's interest and target paydown, the fees) out.
        years, row = c.printed_class_b
        for year in years:
            b_year = sum((paid["b"].get(p, 0) for p in range(12 * (year - 1) + 1, 12 * year + 1)),
                         D("0"))
            assert abs(b_year - row[year - 1]) <= 500, (c.name, year)
    if c.issuer_fee_bounds and c.issuer_fee_bounds[1]:
        # Paddock: 1.5 bp of $67,000,000 is $10,050 a year: the cap holds it to $10,000.
        issuer = _series("Senior Credit Enhanced Bonds — Issuer fee")
        assert abs(abs(sum((issuer.get(p, D(0)) for p in range(1, 13)), D("0"))) - 10000) < CENT

    # ── The end: the reserves come back and Class A is repaid ───────────────
    held = sum((D(c.uses[k]) for k in c.held), D("0"))
    released = _series(f"Subordinate Class A{HELD_RESERVES_RELEASE_SUFFIX}")
    assert released == {120: held}
    # The memorandum redeems Class A with them in $5,000 units.
    assert (held / 5000).to_integral_value(rounding=ROUND_DOWN) * 5000 == c.release_printed
    # At the sale Class A gets what it still owes back with that month's
    # interest (its par, less what its target schedule paid down; what was
    # set aside toward the last date bears interest until then).
    left_a = replay[119][0][1]
    month_120 = (replay[114][0][1] * D(c.class_a_rate) / 1200).quantize(CENT)
    assert abs(paid["a"][120] - left_a - month_120) <= CENT, (c.name, paid["a"][120] - left_a)

    # ── The memorandum's projection, read back ──────────────────────────────
    pr = c.projection
    check_projection(pr, rows, share, earnings_entered=True)
    for year in range(2, 10):
        # The Coverage Test as the projection prints it: Available Cash Flow
        # (the reserves' earnings in it) over the year's Class A interest,
        # the printed ratio from the projection's steady years on.
        acf = share * by_year(rows, "net_cash_flow", year)
        assert acf / a_interest[year] >= D(c.coverage_test), (c.name, year)
        if year in pr.years:
            assert abs(acf / a_interest[year] - D(pr.dscr[year - 1])) <= D("0.006"), (c.name, year)
    if c.printed_fees:
        years, row = c.printed_fees
        for year in years:
            assert abs(fee_years[year - 1] - row[year - 1]) <= 5, (c.name, year)

    # ── FOLLOWUPS 405b: the senior coverage counts the reserves' earnings ──
    senior_mod = await session.get(CapitalModule, ids["senior"])
    cov = {r["year"]: r for r in senior_mod.source["coverage_by_year"]}
    monthly = (held * D(c.earnings_pct) / 1200).quantize(CENT)
    for y in range(1, 11):
        assert abs(D(cov[y]["noi"]) - by_year(rows, "noi", y) - 12 * monthly) <= 1, (c.name, y)
    if c.senior_dscr:
        # Read against the print: its NOI has the issuer fee inside (the
        # engine charges it as the senior's fee), its senior debt service is
        # the bonds' payments with Freddie's fees plus the Conventional Loan's.
        ce = _series("Senior Credit Enhanced Bonds — Credit enhancement and servicing")
        for y in pr.years:
            months = range(12 * (y - 1) + 1, 12 * y + 1)
            ds = sum((both.get(p, D(0)) + ce.get(p, D(0)) for p in months), D("0"))
            noi_print = D(cov[y]["noi"]) - pr.issuer[y - 1]
            assert abs(noi_print / ds - D(c.senior_dscr[y - 1])) <= D("0.006"), (c.name, y)
            # Without the earnings it reads under the print.
            assert (noi_print - 12 * monthly) / ds < D(c.senior_dscr[y - 1]) - D("0.015"), (c.name, y)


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
async def test_evergreen_fee_on_calendar_years_is_not_how_the_projection_steps(
    session: AsyncSession,
) -> None:
    """The memorandum says the Project Administrator's $275,000 grows 3%
    "for the first ten fiscal years" (pdf 19), and the Borrower's fiscal
    year ends December 31 (pdf 16). Entered with the fee stepping each
    January 1 (FOLLOWUPS 405b), bond year 1 (October 2026 to September 2027)
    has three months at $275,000 and nine at $283,250. The projection does
    not step that way: from year 4 its fees row is the loan-year figure
    exactly (300,500, 309,515, ... 348,362), as the rebuild above enters it,
    and its years 2 and 3 (295,620 and 279,378 against 283,250 and 291,748)
    are a $12,370 shift that nets to nothing, which no step rule makes (the
    Project Administrator Agreement runs in one-year terms from the bonds'
    issue, pdf 19). So the rebuild keeps the loan years."""
    c = dataclasses.replace(EVERGREEN, fee_calendar_steps=True)
    ids = await _seed(session, c)
    a = await session.get(CapitalModule, ids["a"])
    assert a.source["leftover_cash_first_month"] == "2026-10"
    fee_years = [D(x) for x in a.source["leftover_cash_fee_paid"]["by_year"]]
    years, row = c.printed_fees

    def due(year: int) -> Decimal:
        # Each month's twelfth of the calendar year's fee, in cents.
        total = D(0)
        for m in range(12 * (year - 1), 12 * year):
            step = (9 + m) // 12
            total += (D(c.fee_annual) * D("1.03") ** min(step, 10) / 12).quantize(CENT)
        return total

    for year in years:
        # Paid in full once the early shortfall is made up, on calendar steps.
        assert abs(fee_years[year - 1] - due(year)) <= 1, year
        # $6,000 to $8,000 a year over the printed row: further from it.
        assert D("6000") < fee_years[year - 1] - row[year - 1] < D("8000"), year
    assert abs(due(4) - D("307261")) <= 1


@pytest.mark.asyncio
@pytest.mark.integration
async def test_paddock_club_and_fairways_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, PADDOCK)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_clipper_cove_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, CLIPPER)
