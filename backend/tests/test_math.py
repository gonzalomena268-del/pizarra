import numpy as np
import pytest

from futbol.engine.markets import MARKETS, hits, settle
from futbol.engine.matrix import M1, M2, MX, OV, count_pmf, devig, poisson_matrix, reconcile
from futbol.sources.external import parse_bet


def test_matrix_sums_to_one_and_reconciles():
    M = poisson_matrix(np.array([1.6, 0.8]), np.array([1.1, 2.3]), -0.06)
    assert np.allclose(M.sum((1, 2)), 1) and (M >= 0).all()
    p = np.array([[0.5, 0.27, 0.23], [0.15, 0.22, 0.63]]); o = np.array([0.51, 0.6])
    R = reconcile(M, p, o)
    for j, m in enumerate((M1, MX, M2)):
        assert np.allclose((R * m).sum((1, 2)), p[:, j], atol=2e-3)
    assert np.allclose((R * OV).sum((1, 2)), o, atol=2e-3)


def test_devig():
    p = devig([[2.0, 3.4, 4.0], [1.91, 1.91, 50.0]])
    assert np.allclose(p.sum(1), 1) and (p[0] < 1 / np.array([2.0, 3.4, 4.0])).all()
    # la corrección de potencia quita proporcionalmente más a las cuotas altas
    q = 1 / np.array([2.0, 3.4, 4.0])
    assert p[0, 2] / q[2] < p[0, 0] / q[0]


@pytest.mark.parametrize("mu,phi", [(9.8, 1.15), (4.2, 1.12), (5.0, 0.95)])
def test_count_pmf(mu, phi):
    p = count_pmf(mu, phi); k = np.arange(len(p))
    assert p.sum() == pytest.approx(1) and (p * k).sum() == pytest.approx(mu, rel=0.01)
    if phi > 1.01:
        assert ((k - mu) ** 2 * p).sum() == pytest.approx(phi * mu, rel=0.02)


def test_markets_are_complementary():
    g = {k: np.random.default_rng(1).integers(0, 9, 500) for k in ("hg", "ag", "co", "hc", "ac", "ca")}
    for mk, (_, sels) in MARKETS.items():
        n = sum(hits(mk, s, g).astype(int) for s in sels)
        assert (n == (2 if mk == "DC" else 1)).all(), mk


class M:
    status = "finished"; hg = 2; ag = 1; hc = 6; ac = 4; hy = 2; ay = 3; hr = 0; ar = 1


def test_settle():
    assert settle("1X2", "1", M) and not settle("1X2", "X", M) and settle("DC", "12", M)
    assert settle("OU2.5", "over", M) and settle("OU3.5", "under", M) and settle("BTTS", "yes", M)
    assert settle("CO9.5", "over", M) and settle("CA5.5", "over", M) and settle("AC4.5", "under", M)

    class P(M):
        hc = None
    assert settle("CO9.5", "over", P) is None

    class S(M):
        status = "live"
    assert settle("1X2", "1", S) is None


def test_api_football_mapping():
    assert parse_bet("Match Winner", "Home") == ("1X2", "1")
    assert parse_bet("Goals Over/Under", "Over 2.5") == ("OU2.5", "over")
    assert parse_bet("Double Chance", "Draw/Away") == ("DC", "X2")
    assert parse_bet("Corners Over Under", "Under 9.5") == ("CO9.5", "under")
    assert parse_bet("Goals Over/Under", "Over 2.25") is None and parse_bet("Otra", "Home") is None
