"""Checks of the pricing building blocks (no market data needed)."""
import datetime as dt
import math

import numpy as np
import pytest

from fcxhedge import market as mk
from fcxhedge import tools as tl


def test_black76_put_call_parity():
    F, K, T, sigma, df = 6.5, 5.2, 0.75, 0.28, 0.97
    call = float(mk.black76(F, K, T, sigma, df, True))
    put = float(mk.black76(F, K, T, sigma, df, False))
    assert call - put == pytest.approx(df * (F - K), abs=1e-12)


def test_black76_implied_vol_roundtrip():
    F, K, T, df = 6.5, 5.5, 1.1, 0.95
    price = float(mk.black76(F, K, T, 0.31, df, False))
    assert mk.black76_iv(price, F, K, T, df, False) == pytest.approx(0.31, abs=1e-6)


def test_curve_shift_and_discount_factors():
    c = tl.Curve(dt.date(2026, 11, 10), 0.04, -0.005, 0.01, 0.0, 2.0, 10.0)
    t = np.array([0.5, 2.0, 10.0])
    assert np.allclose(c.shifted(25).zero(t) - c.zero(t), 0.0025)
    assert np.allclose(c.df(t), np.exp(-c.zero(t) * t))


def test_bond_spread_dv01_cs01_on_flat_curve():
    curve = tl.Curve(dt.date(2026, 11, 10), 0.04, 0.0, 0.0, 0.0, 1.0, 10.0)
    bond = tl.FixedBond("test 5% 2031", 0.05, dt.date(2031, 9, 1), dt.date(2016, 9, 1), frequency=2,
                        day_count="THIRTY_360_BOND")
    asof = dt.date(2026, 11, 12)
    st = tl.settle_date(asof)
    dirty = tl.pv_on_curve(bond, curve, st, z=0.02)
    bond.price = dirty - float(bond.fp().accrued_interest(tl._fp_date(st), 100.0))
    a = tl.analyse(bond, curve, asof)
    assert a["z_spread"] == pytest.approx(0.02, abs=1e-8)
    assert a["dv01_curve"] < 0
    assert a["cs01"] == pytest.approx(a["dv01_curve"], rel=1e-6)      # flat curve: +1 bp rate = +1 bp spread
    # sensitivity to a continuously compounded rate = Macaulay duration = modified x (1 + y/2) for semi-annual coupons
    assert -a["dv01_curve"] * 1e4 / a["dirty"] == pytest.approx(a["modified"] * (1 + a["ytm"] / 2), rel=0.01)


def test_density_from_flat_smile_is_lognormal():
    S, T, r, vol = 6.0, 1.0, 0.04, 0.25
    F = S * math.exp(r * T)
    strikes = F * np.linspace(0.6, 1.6, 21)
    d = tl.chain_density(strikes, np.full_like(strikes, vol), S, T, r)
    assert d is not None
    assert d["sd_log"] == pytest.approx(vol * math.sqrt(T), rel=0.02)
    assert d["mean_log"] == pytest.approx((r - 0.5 * vol ** 2) * T, abs=0.01)
    assert d["neg_mass"] < 1e-3


def test_model_free_variance_of_flat_smile():
    m = tl.qmoms_moments(np.linspace(0.5, 1.6, 45), np.full(45, 0.25), 365, 0.04)
    assert m is not None
    assert m["mfiv_bkm"] == pytest.approx(0.25 ** 2, rel=0.05)
