"""Matriz de marcadores: única fuente de todas las probabilidades de goles, para que sean coherentes entre sí."""
from __future__ import annotations

import numpy as np
from scipy.special import gammaln

N = 11
_k = np.arange(N)
H, A = np.meshgrid(_k, _k, indexing="ij")
M1, MX, M2 = H > A, H == A, H < A
OV = H + A > 2.5


def poisson_matrix(lh, la, rho=0.0):
    """(n,) -> (n,N,N) con la corrección de Dixon-Coles para marcadores bajos."""
    lh, la = np.atleast_1d(lh)[:, None], np.atleast_1d(la)[:, None]
    ph = np.exp(_k * np.log(lh) - lh - gammaln(_k + 1)); pa = np.exp(_k * np.log(la) - la - gammaln(_k + 1))
    M = ph[:, :, None] * pa[:, None, :]
    if rho:
        l, m = lh[:, 0], la[:, 0]
        M[:, 0, 0] *= np.maximum(1 - l * m * rho, 0.01); M[:, 0, 1] *= 1 + l * rho
        M[:, 1, 0] *= 1 + m * rho; M[:, 1, 1] *= 1 - rho
    return M / M.sum((1, 2), keepdims=True)


def reconcile(M, p1x2, pover, iters=40):
    """Ajuste proporcional iterativo: cambia lo mínimo la matriz para respetar 1X2 y más de 2,5."""
    M = M.copy()
    p1x2, pover = np.atleast_2d(p1x2), np.atleast_1d(pover)
    for _ in range(iters):
        for j, mk in enumerate((M1, MX, M2)):
            s = (M * mk).sum((1, 2)); M = np.where(mk, M * (p1x2[:, j] / s)[:, None, None], M)
        s = (M * OV).sum((1, 2))
        M = np.where(OV, M * (pover / s)[:, None, None], M * ((1 - pover) / (1 - s))[:, None, None])
    return M / M.sum((1, 2), keepdims=True)


def devig(odds):
    """Elimina el margen por el método de potencia. odds: (n,k) -> probabilidades (n,k)."""
    q = 1 / np.atleast_2d(np.asarray(odds, float))
    lo, hi = np.full(len(q), 0.3), np.full(len(q), 4.0)
    for _ in range(50):
        mid = (lo + hi) / 2
        s = (q ** mid[:, None]).sum(1)
        lo, hi = np.where(s > 1, mid, lo), np.where(s > 1, hi, mid)
    p = q ** ((lo + hi) / 2)[:, None]
    return p / p.sum(1, keepdims=True)


def fit_rho(lh, la, hg, ag):
    best = (np.inf, 0.0)
    for rho in np.linspace(-0.16, 0.08, 25):
        M = poisson_matrix(lh, la, rho)
        ll = -np.log(np.clip(M[np.arange(len(lh)), np.clip(hg, 0, N - 1).astype(int), np.clip(ag, 0, N - 1).astype(int)], 1e-12, 1)).mean()
        best = min(best, (ll, rho))
    return float(best[1])


def count_pmf(mu, phi, n=41):
    """Recuentos (córneres, tarjetas): binomial negativa con varianza phi·media, o Poisson si phi<=1."""
    k = np.arange(n); mu = float(mu)
    if phi <= 1.01:
        p = np.exp(k * np.log(mu) - mu - gammaln(k + 1))
    else:
        r = mu / (phi - 1); q = 1 / phi
        p = np.exp(gammaln(k + r) - gammaln(r) - gammaln(k + 1) + r * np.log(q) + k * np.log(1 - q))
    return p / p.sum()
