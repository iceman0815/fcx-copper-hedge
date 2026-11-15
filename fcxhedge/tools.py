"""Small numerical building blocks used across the package.

- SABR smile per expiry (Hagan et al. 2002, via `pysabr`) and the Breeden-Litzenberger risk-neutral density
- model-free implied moments via `qmoms` (G. Vilkov, MIT licence, https://github.com/vilkovgr/qmoms)
- Nelson-Siegel-Svensson zero curve container
- fixed-coupon bond analytics (FinancePy schedules, YTM, Z-spread, DV01, CS01)

Units: T in years (ACT/365F), vols and rates as decimals, bond prices per 100 nominal.
"""
from __future__ import annotations

import datetime as dt
import math
import warnings
from dataclasses import dataclass, field, replace

import numpy as np
from scipy.optimize import brentq
from scipy.special import ndtr

DENSITY_MOVES = (-0.20, -0.15, -0.10, -0.05, 0.0, 0.05, 0.10, 0.15, 0.20)


# ------------------------------------------------------------------------------------------------ options
def bs_call(S, K, T, r, sigma) -> np.ndarray:
    """Black-Scholes call price (no dividends), vectorised; used to turn the SABR smile into call prices."""
    S, K, T, r, sigma = (np.asarray(x, dtype=float) for x in (S, K, T, r, sigma))
    sqrtT = np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * sqrtT)
    d2 = d1 - sigma * sqrtT
    return S * ndtr(d1) - K * np.exp(-r * T) * ndtr(d2)


@dataclass
class SabrSmile:
    forward: float
    T: float
    alpha: float
    rho: float
    volvol: float
    beta: float
    n_points: int
    rmse_pts: float          # fit error in vol points

    def iv(self, K) -> np.ndarray:
        from pysabr.models.hagan_2002_lognormal_sabr import lognormal_vol
        K = np.atleast_1d(np.asarray(K, dtype=float))
        return np.array([lognormal_vol(k, self.forward, self.T, self.alpha, self.beta, self.rho, self.volvol) for k in K])


def fit_sabr(strikes, ivs, forward: float, T: float, beta: float = 1.0) -> SabrSmile | None:
    """Fit a lognormal SABR smile to one expiry (ivs as decimals, at least 4 points)."""
    from pysabr import Hagan2002LognormalSABR
    strikes = np.asarray(strikes, dtype=float)
    ivs = np.asarray(ivs, dtype=float)
    ok = np.isfinite(strikes) & np.isfinite(ivs) & (ivs > 0.01) & (ivs < 5)
    strikes, ivs = strikes[ok], ivs[ok]
    if len(strikes) < 4 or T <= 0:
        return None
    model = Hagan2002LognormalSABR(f=forward, t=T, beta=beta)
    atm = float(ivs[np.argmin(np.abs(strikes - forward))])
    alpha, rho, volvol = model.fit(strikes, ivs * 100, initial_guess=[atm * forward ** (1 - beta), -0.2, 1.0])
    smile = SabrSmile(forward, T, float(alpha), float(rho), float(volvol), beta, len(strikes), 0.0)
    smile.rmse_pts = float(np.sqrt(np.mean((smile.iv(strikes) - ivs) ** 2)) * 100)
    return smile


def chain_density(strikes, ivs, S: float, T: float, r: float, n_grid: int = 401, width_sd: float = 5.0) -> dict | None:
    """Risk-neutral density at expiry (Breeden-Litzenberger): SABR smile -> call prices on a fine strike grid ->
    second derivative in the strike. Negative density (smile arbitrage) is set to zero and reported as a share."""
    strikes, ivs = np.asarray(strikes, dtype=float), np.asarray(ivs, dtype=float)
    if T <= 0 or S <= 0:
        return None
    F = S * math.exp(r * T)
    smile = fit_sabr(strikes, ivs, F, T)
    if smile is None:
        return None
    sd = float(smile.iv(F)[0]) * math.sqrt(T)
    K = F * np.exp(np.linspace(-width_sd * sd, width_sd * sd, n_grid))
    C = bs_call(S, K, T, r, smile.iv(K))
    h0, h1 = K[1:-1] - K[:-2], K[2:] - K[1:-1]                       # three-point rule on an uneven grid
    d2 = 2 * (h0 * C[2:] - (h0 + h1) * C[1:-1] + h1 * C[:-2]) / (h0 * h1 * (h0 + h1))
    dens = math.exp(r * T) * d2
    Kc = K[1:-1]
    neg = float(-np.trapezoid(np.minimum(dens, 0), Kc))
    dens = np.maximum(dens, 0)
    mass = float(np.trapezoid(dens, Kc))
    if not np.isfinite(mass) or mass <= 0:
        return None
    dens = dens / mass
    x = np.log(Kc / S)
    w = dens * np.gradient(Kc)
    w = w / w.sum()
    mean = float((w * x).sum())
    var = float((w * (x - mean) ** 2).sum())
    skew = float((w * (x - mean) ** 3).sum() / var ** 1.5) if var > 0 else float("nan")
    cdf = np.cumsum(w)

    def quantile(p):
        return float(math.exp(x[min(np.searchsorted(cdf, p), len(x) - 1)]) - 1)

    return {"strikes": Kc.tolist(), "density": dens.tolist(), "S": S, "T": T, "forward": F,
            "mean_log": mean, "sd_log": math.sqrt(var), "skew": skew,
            "quantiles": {f"q{int(p * 100):02d}": quantile(p) for p in (0.05, 0.25, 0.5, 0.75, 0.95)},
            "prob_below": {mv: float(w[x < math.log1p(mv)].sum()) for mv in DENSITY_MOVES},
            "neg_mass": neg / (mass + neg) if mass + neg > 0 else 0.0,
            "n_points": smile.n_points, "rmse_pts": smile.rmse_pts, "sabr_rho": smile.rho}


def qmoms_moments(mnes, iv, days: int, rate: float) -> dict | None:
    """Model-free implied moments of one expiry (qmoms_compute). mnes = K/S, iv annualised, rate continuous p.a."""
    from qmoms import default_params, qmoms_compute
    mnes, iv = np.asarray(mnes, dtype=float), np.asarray(iv, dtype=float)
    ok = np.isfinite(mnes) & np.isfinite(iv) & (iv > 0.01) & (iv < 3.0) & (mnes > 0)
    if ok.sum() < 4 or days <= 0:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        out = qmoms_compute(mnes[ok], iv[ok], int(days), float(rate), default_params, output="dict")
    if not out or not np.isfinite(out.get("mfiv_bkm", np.nan)):
        return None
    return {k: (float(v) if isinstance(v, (int, float, np.floating)) and np.isfinite(v) else None) for k, v in out.items()}


# ------------------------------------------------------------------------------------------------ curve
@dataclass(frozen=True)
class Curve:
    """Nelson-Siegel-Svensson zero curve (continuous compounding, ACT/365F)."""
    asof: dt.date
    beta0: float
    beta1: float
    beta2: float
    beta3: float
    tau1: float
    tau2: float
    kind: str = ""
    source: str = ""

    def zero(self, t) -> np.ndarray:
        t = np.maximum(np.asarray(t, dtype=float), 1e-6)
        x1, x2 = t / self.tau1, t / self.tau2
        e1, e2 = np.exp(-x1), np.exp(-x2)
        f1 = (1 - e1) / x1
        return self.beta0 + self.beta1 * f1 + self.beta2 * (f1 - e1) + self.beta3 * ((1 - e2) / x2 - e2)

    def df(self, t) -> np.ndarray:
        t = np.asarray(t, dtype=float)
        return np.exp(-self.zero(t) * t)

    def shifted(self, bp: float) -> "Curve":
        """Parallel shift by `bp` basis points (only beta0 moves)."""
        return replace(self, beta0=self.beta0 + bp / 1e4)


def years(d0: dt.date, d1: dt.date) -> float:
    return (d1 - d0).days / 365.0


# ------------------------------------------------------------------------------------------------ bonds
FREQ = {1: "ANNUAL", 2: "SEMI_ANNUAL", 4: "QUARTERLY", 12: "MONTHLY"}


def _fp_date(d: dt.date):
    from financepy.utils.date import Date
    return Date(d.day, d.month, d.year)


def _py_date(d) -> dt.date:
    return dt.date(d.y, d.m, d.d)


@dataclass
class FixedBond:
    name: str
    coupon: float                     # decimal p.a.
    maturity: dt.date
    issue: dt.date
    price: float | None = None        # clean price in %
    nominal: float = 10_000.0
    frequency: int = 1                # coupons per year
    day_count: str = "ACT_ACT_ICMA"
    issuer: str = ""
    notes: list[str] = field(default_factory=list)

    def fp(self):
        """FinancePy bond (schedule generated backwards from maturity)."""
        from financepy.products.bonds.bond import Bond
        from financepy.utils.day_count import DayCountTypes
        from financepy.utils.frequency import FrequencyTypes
        return Bond(_fp_date(self.issue), _fp_date(self.maturity), self.coupon,
                    FrequencyTypes[FREQ[self.frequency]], DayCountTypes[self.day_count])

    def flows(self, settle: dt.date) -> list[tuple[dt.date, float]]:
        """Cash flows after the settlement date per 100 nominal (coupons + redemption)."""
        b = self.fp()
        out = [(_py_date(d), 100 * a) for d, a in zip(b.payment_dts[1:], b.flow_amounts[1:]) if _py_date(d) > settle]
        if out:
            out[-1] = (out[-1][0], out[-1][1] + 100.0)
        return out


def settle_date(asof: dt.date, days: int = 2) -> dt.date:
    """T+2 business days (holidays ignored)."""
    d = asof
    while days:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            days -= 1
    return d


def pv_on_curve(bond: FixedBond, curve: Curve, settle: dt.date, z: float = 0.0, shift_bp: float = 0.0,
                anchor: dt.date | None = None) -> float:
    """Dirty price per 100 = sum of cash flows x exp(-(zero(t) + shift + z) * t)."""
    c = curve.shifted(shift_bp) if shift_bp else curve
    fl = bond.flows(anchor or settle)
    t = np.array([years(settle, d) for d, _ in fl])
    a = np.array([x for _, x in fl])
    return float((a * np.exp(-(c.zero(t) + z) * t)).sum())


def z_spread(bond: FixedBond, curve: Curve, settle: dt.date, dirty: float) -> float:
    return brentq(lambda z: pv_on_curve(bond, curve, settle, z) - dirty, -0.05, 1.0)


def analyse(bond: FixedBond, curve: Curve, asof: dt.date) -> dict:
    """YTM and modified duration (FinancePy, ICMA convention), Z-spread to the curve, CS01 (+1 bp Z-spread) and
    DV01 (+1 bp parallel curve shift), both per 100 nominal and negative for a long bond."""
    from financepy.utils.global_types import YTMCalcType
    conv = YTMCalcType.UK_DMO
    settle = settle_date(asof)
    b, s = bond.fp(), _fp_date(settle)
    acc = float(b.accrued_interest(s, 100.0))
    clean = float(bond.price)
    dirty = clean + acc
    ytm = float(b.yield_to_maturity(s, clean, conv))
    z = z_spread(bond, curve, settle, dirty)
    return {"settle": settle, "years": years(settle, bond.maturity), "accrued": acc, "clean": clean, "dirty": dirty,
            "ytm": ytm, "modified": float(b.modified_duration(s, ytm, conv)), "z_spread": z,
            "cs01": pv_on_curve(bond, curve, settle, z + 1e-4) - dirty,
            "dv01_curve": pv_on_curve(bond, curve, settle, z, shift_bp=1) - dirty}
