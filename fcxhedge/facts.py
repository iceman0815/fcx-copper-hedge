"""Facts and assumptions register.

Every number used by the model is registered here with
  status:  'reported'   = stated in a primary source (10-K FY2025, Q3 2026 release, Q3 2026 call)
           'market'     = market data with timestamp (IB, LME/Westmetall, US Treasury, Yahoo)
           'derived'    = arithmetic on reported/market numbers (formula given in the note)
           'assumption' = our illustrative assumption (never a company fact)
  source:  document and page (PDF page numbers of the company filings listed in data/README.md)
Following the course rule: "Never merge those categories."
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

K10 = "10-K FY2025"
Q3R = "Q3 2026 earnings release (27 Oct 2026)"
Q3C = "Q3 2026 earnings call (27 Oct 2026, transcript fool.com)"


@dataclass
class Fact:
    key: str
    value: float | str
    unit: str
    status: str
    source: str
    note: str = ""


_F: dict[str, Fact] = {}


def add(key, value, unit, status, source, note=""):
    _F[key] = Fact(key, value, unit, status, source, note)


def F(key: str):
    return _F[key].value


def table(status: str | None = None) -> pd.DataFrame:
    rows = [vars(f) for f in _F.values() if status is None or f.status == status]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- company: operations & guidance (reported)
add("cu_sales_2025", 3574, "Mlbs", "reported", f"{K10}", "consolidated copper sales 2025")
add("cu_sales_2026_guid_10k", 3380, "Mlbs", "reported", f"{K10} PDF p.85", "US 1,400 / SA 1,080 / Indonesia 900")
add("cu_sales_2026_guid_q3", 3000, "Mlbs", "reported", f"{Q3R} p.1", "incl. 875 Mlbs in Q4 2026; US ~1.3 bn, SA ~1.0 bn, PTFI ~0.7 bn")
add("cu_sales_2027_guid", 3700, "Mlbs", "reported", f"{Q3C}", "'over 20%' growth vs 2026; cut ~2.5% vs July estimate")
add("cu_sales_2028_guid", 4000, "Mlbs", "reported", f"{Q3C}", "'over 4.0 billion pounds'")
add("cu_grasberg_2027", 1200, "Mlbs", "reported", f"{Q3C} (call summary, unverified)", "Grasberg ~0.7 bn lbs 2026 -> ~1.2 bn lbs 2027")
add("au_sales_2026_guid_q3", 649, "koz", "reported", f"{Q3R} p.1")
add("au_growth_2027", 0.50, "x", "reported", f"{Q3C}", "'more than a 50% increase' in gold volumes 2027")
add("mo_sales_2026_guid_q3", 93, "Mlbs", "reported", f"{Q3R} p.1", "moly 'unchanged for the three-year period'")
add("capex_2027_guid", 5.2, "USD bn", "reported", f"{Q3C}", "+~$0.4bn vs July estimate; Bagdad expansion ($4.5bn) excluded")
add("capex_2026_guid", 4.4, "USD bn", "reported", f"{Q3R} p.1")
add("ebitda_2728_at5", 12.0, "USD bn p.a.", "reported", f"{Q3C}", "'over $12 billion' avg 2027/28 at $5 Cu, $4,000 Au, $32 Mo")
add("ebitda_2728_at7", 19.5, "USD bn p.a.", "reported", f"{Q3C}", "avg 2027/28 at $7 Cu")
add("ocf_2728_at5", 9.0, "USD bn p.a.", "reported", f"{Q3C}", "'over $9 billion per year'")
add("ocf_2728_at7", 15.0, "USD bn p.a.", "reported", f"{Q3C}", "'approximately $15 billion'")
add("sens_ebitda_cu_2728", 390, "USD m per 0.10 $/lb", "reported", f"{Q3C}")
add("sens_ebitda_au_2728", 105, "USD m per 100 $/oz", "reported", f"{Q3C}")
add("sens_ebitda_mo_2728", 85, "USD m per 1 $/lb", "reported", f"{Q3C}")
add("sens_ocf_cu_2026_10k", 330, "USD m per 0.10 $/lb", "reported", f"{K10} PDF p.86", "full-year 2026 at 3.38 bn lbs")
add("sens_ocf_cu_q4_2026", 75, "USD m per 0.10 $/lb", "reported", f"{Q3R} p.10", "Q4 2026 only (875 Mlbs)")
add("ocf_2026_guid", 8.5, "USD bn", "reported", f"{Q3R} p.1", "at $6.50 Cu Q4")
add("uncc_2026", 1.90, "$/lb", "reported", f"{Q3R} p.1", "consolidated unit net cash cost 2026")
add("uncc_us_2026", 3.08, "$/lb", "reported", f"{Q3R} p.6")
add("uncc_sa_2026", 2.59, "$/lb", "reported", f"{Q3R} p.7")
add("uncc_id_2026", -1.25, "$/lb", "reported", f"{Q3R} p.9", "net cash credit")
add("site_cost_us_q3", 3.93, "$/lb", "reported", f"{Q3R} p.5")
add("site_cost_sa_q3", 3.14, "$/lb", "reported", f"{Q3R} p.6")
add("site_cost_id_q3", 1.92, "$/lb", "reported", f"{Q3R} p.8")
add("grasberg_capacity_q3", 0.67, "share", "reported", f"{Q3R} p.8", "80% mid-2027, ~full by YE2027")
add("ptfi_normal_cu", 1700, "Mlbs p.a.", "reported", f"{Q3R} p.7", "underground at normal rates; 1.3 Moz gold")
add("energy_share_costs_2026", 0.17, "share", "reported", f"{K10} PDF p.95", "energy ~17% of copper mine site costs 2026 (15% in 2025)")
add("diesel_gallons_2025", 275, "m gallons", "reported", f"{K10} PDF p.95")
add("insurance_limit", 1.0, "USD bn", "reported", f"{K10} PDF p.105",
    "property & BI cover up to $1.0bn (limit $0.7bn underground) after $0.5bn deductible")
add("insurance_gain_2026", 0.699, "USD bn", "reported", f"{Q3R} p.IV", "PTFI mud-rush insurance settlement (9M 2026)")
add("no_political_risk_insurance", "true", "-", "reported", f"{K10} PDF p.58", "'we do not maintain political risk insurance'")
add("refined_cu_tariff", "15% from Jan-2027, 30% 2028 (under reassessment)", "-", "reported", f"{K10} PDF p.13")
add("comex_lme_prem_2025", 0.07, "share", "reported", f"{K10} PDF p.5", "2025 avg COMEX 7% above LME")

# ownership
add("own_ptfi", 0.4876, "share", "reported", f"{Q3R} p.7", "~37% from 2042 under MOU")
add("own_cv", 0.5566, "share", "reported", f"{Q3R} p.6", "55.08% before May 2026")
add("own_elabra", 0.51, "share", "reported", f"{Q3R} p.6")
add("own_morenci", 0.72, "share", "reported", f"{Q3R} p.5", "proportionally consolidated")

# ---------------------------------------------------------------- balance sheet & financing (reported)
add("cash_q3", 4.335, "USD bn", "reported", f"{Q3R} p.V")
add("debt_q3", 9.398, "USD bn", "reported", f"{Q3R} p.V")
add("smelter_debt_q3", 3.237, "USD bn", "reported", f"{Q3R} p.IX", "PTFI notes + $250m revolver, excluded from net-debt target")
add("net_debt_ex_smelter_q3", 1.826, "USD bn", "reported", f"{Q3R} p.IX")
add("net_debt_target", "3.0-4.0", "USD bn", "reported", f"{Q3R} p.11", "excl. PTFI smelter debt; payout framework up to 50% of available CF")
add("revolver_fcx", 3.0, "USD bn", "reported", f"{Q3R} p.10", "undrawn; extended to 2031")
add("revolver_ptfi_avail", 1.5, "USD bn", "reported", f"{Q3R} p.10", "$1.75bn, $0.25bn drawn")
add("revolver_cv", 0.35, "USD bn", "reported", f"{Q3R} p.10")
add("maturity_2027_ptfi", 0.748, "USD bn", "reported", f"{K10} PDF p.143 / {Q3R} p.11", "4.763% due Apr-2027")
add("maturity_2027_fcx", 0.565, "USD bn", "reported", f"{K10} PDF p.143", "5.00% FCX Sep-2027 $450m + 7 1/8% FMC Nov-2027 $115m")
add("debt_wavg_rate", 0.052, "share", "reported", f"{Q3R} p.10")
add("fixed_share_debt", 0.93, "share", "reported", f"{K10} PDF p.114")
add("variable_debt", 0.692, "USD bn", "reported", f"{K10} PDF p.114", "PTFI revolver $250m + Atlantic Copper lines ~$0.44bn")
add("shares_out", 1.437, "bn", "reported", f"{K10}", "~1.4bn at 26-Oct-2026 (Q3R p.11)")
add("dividend_q", 0.15, "USD/share/quarter", "reported", f"{Q3R} p.11", "$0.075 base + $0.075 variable")
add("rating", "Baa2 / BBB / BBB- (stable)", "-", "reported", f"{K10}")

# ---------------------------------------------------------------- existing derivatives (reported, 10-K Note 12)
add("fv_hedge_cu", 104, "Mlbs", "reported", f"{K10} PDF p.167", "futures/swaps for fixed-price customers, avg $5.05, to Dec-2027 (convert fixed->COMEX average)")
add("prov_sales_q3", 239, "Mlbs", "reported", f"{Q3R} p.X", "provisionally priced at $6.55 (134 Mlbs net of NCI)")
add("atlantic_fwd", 79, "Mlbs", "reported", f"{K10} PDF p.168", "net forward sales at $5.36 to Feb-2026 (pricing-period mismatch hedge)")
add("hedge_policy", "no speculative derivatives; production not price-hedged", "-", "reported", f"{K10} PDF p.167")

# ---------------------------------------------------------------- FX sensitivities (reported, 10% move, USD m costs)
add("fx_idr_payments", 1102, "USD m", "reported", f"{K10} PDF p.114", "10%: -100 / +122")
add("fx_aud_payments", 236, "USD m", "reported", f"{K10} PDF p.114", "10%: -21 / +26")
add("fx_pen_payments", 653, "USD m", "reported", f"{K10} PDF p.114", "10%: -59 / +73")
add("fx_clp_payments", 298, "USD m", "reported", f"{K10} PDF p.114", "10%: -27 / +33")
add("fx_eur_payments", 203, "USD m", "reported", f"{K10} PDF p.114", "10%: -18 / +23")


def assumptions() -> pd.DataFrame:
    return table("assumption")
