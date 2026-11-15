"""Consistency checks of the stored results (out/FCX_hedge_tables.xlsx) - the claims the report relies on."""
import pandas as pd
import pytest

from fcxhedge import OUT

XL = OUT / "FCX_hedge_tables.xlsx"
A = "bootstrap_equal"


@pytest.fixture(scope="module")
def xl():
    if not XL.exists():
        pytest.skip("out/FCX_hedge_tables.xlsx not found")
    return {s: pd.read_excel(XL, sheet_name=s) for s in ("calibration", "approach_summary", "pricing", "risk_attribution",
                                                       "grid", "events")}


def _g(xl, strategy, ratio=0.5):
    g = xl["grid"]
    return g[(g.approach == A) & (g.strategy == strategy) & (g.ratio == ratio)].iloc[0]


def test_calibration_hits_management_guidance(xl):
    c = xl["calibration"].dropna(subset=["ebitda_target"])
    assert ((c.ebitda_model / c.ebitda_target - 1).abs() < 0.03).all()
    assert ((c.ocf_model / c.ocf_target - 1).abs() < 0.03).all()


def test_price_models_are_driftless(xl):
    m = xl["approach_summary"].set_index("approach")["mean"]
    assert ((m / m["market"] - 1).abs() < 0.005).all()


def test_put_premia_fall_with_strike_and_collars_cost_nothing(xl):
    p = xl["pricing"].set_index("structure")["avg_cents_per_lb"]
    puts = [p[s] for s in p.index if s.startswith(("Bought puts", "Tail puts"))]      # ATM, 90%, 80%, 70%
    assert puts == sorted(puts, reverse=True) and puts[-1] > 0
    collars = xl["pricing"][xl["pricing"].structure.str.contains("zero cost|Zero-cost")]
    assert (collars.avg_cents_per_lb == 0).all() and (collars.call_strike_pct_avg > 1).all()


def test_copper_is_the_dominant_risk(xl):
    r = xl["risk_attribution"].set_index("factor")
    assert r["ocf_sd_bn"].idxmax() == "copper" and r.loc["copper", "share_of_sum_var"] > 0.8


def test_hedge_tradeoffs_at_half_of_secure_volume(xl):
    put, swap = _g(xl, "put_80"), _g(xl, "swap")
    assert 150 < put.premium_musd < 250                       # ~$200m incl. bid/ask
    assert put.margin_p95 == 0 and swap.margin_p95 > 1000      # options: no variation margin
    assert swap.var_reduction_ocf > put.var_reduction_ocf      # swaps cut more variance ...
    assert swap.delta_p95_ocf < put.delta_p95_ocf < 0          # ... but give up more upside
    assert put.delta_p05_ocf > 0                               # puts lift the bad-year cash flow


def test_wrong_way_risk_in_a_grasberg_outage(xl):
    e = xl["events"]
    d = e[e.event == "mudrush_2025"].set_index("strategy")["delta_ocf_vs_unhedged"]
    assert d["swap"] < -1.0                                   # linear hedge loses when supply loss lifts copper
    assert d["put_80"] > -0.3                                 # puts lose at most their premium
