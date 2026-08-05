from __future__ import annotations

import math
from typing import Iterable

import numpy as np


def clean_weighted(values: Iterable[float], weights: Iterable[float]) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(values, dtype=float)
    w = np.asarray(weights, dtype=float)
    keep = np.isfinite(x) & np.isfinite(w) & (w > 0)
    return x[keep], w[keep]


def weighted_quantile(values: Iterable[float], weights: Iterable[float], probability: float) -> float:
    x, w = clean_weighted(values, weights)
    if x.size == 0:
        return float("nan")
    order = np.argsort(x, kind="mergesort")
    x, w = x[order], w[order]
    cutoff = probability * w.sum()
    index = int(np.searchsorted(np.cumsum(w), cutoff, side="left"))
    return float(x[min(index, x.size - 1)])


def weighted_share(mask: Iterable[bool], weights: Iterable[float]) -> float:
    indicator = np.asarray(mask, dtype=bool)
    w = np.asarray(weights, dtype=float)
    keep = np.isfinite(w) & (w > 0)
    if not np.any(keep):
        return float("nan")
    return float(w[keep & indicator].sum() / w[keep].sum())


def kolmogorov_survival(value: float, tolerance: float = 1e-8) -> float:
    if not math.isfinite(value):
        return float("nan")
    if value <= 0:
        return 1.0
    total = 0.0
    for k in range(1, 101):
        term = 2.0 * ((-1.0) ** (k - 1)) * math.exp(-2.0 * (k ** 2) * (value ** 2))
        total += term
        if abs(term) < tolerance:
            break
    return max(0.0, min(1.0, total))


def weighted_ks_test(
    values_a: Iterable[float], weights_a: Iterable[float],
    values_b: Iterable[float], weights_b: Iterable[float],
) -> dict[str, float]:
    x, wx = clean_weighted(values_a, weights_a)
    y, wy = clean_weighted(values_b, weights_b)
    if x.size == 0 or y.size == 0:
        raise ValueError("Weighted KS requires valid observations in both waves.")
    wx = wx / wx.sum()
    wy = wy / wy.sum()
    n1_eff = 1.0 / float(np.square(wx).sum())
    n2_eff = 1.0 / float(np.square(wy).sum())
    n_eff = (n1_eff * n2_eff) / (n1_eff + n2_eff)

    values = np.concatenate([x, y])
    group = np.concatenate([np.zeros(x.size, dtype=int), np.ones(y.size, dtype=int)])
    weights = np.concatenate([wx, wy])
    order = np.argsort(values, kind="mergesort")
    values, group, weights = values[order], group[order], weights[order]
    cumulative_a = np.cumsum(np.where(group == 0, weights, 0.0))
    cumulative_b = np.cumsum(np.where(group == 1, weights, 0.0))
    end_of_tie = np.r_[values[1:] != values[:-1], True]
    statistic = float(np.max(np.abs(cumulative_a[end_of_tie] - cumulative_b[end_of_tie])))
    root = math.sqrt(n_eff)
    scaled = (root + 0.12 + 0.11 / root) * statistic
    return {"d": statistic, "p_value": kolmogorov_survival(scaled), "n_eff": n_eff}
