#!/usr/bin/env python3
"""Fit the exterior per-plate RENDER_CURVE on a final delivery composite.

Quantile transport against the lightly denoised official plate with a
relaxed slope clamp (the exterior plates carry more contrast than the
interior ones: the official daylight-2 distribution needs mid-band slopes
up to ~2.6; the November plateau failure was a SLOPE->0 collapse, not a
slope>1 expansion, so expansions up to the clamp are safe).

Usage: exterior_curve_fit.py <official.png> <composite.f32> [--max-slope F]
"""
import argparse
import sys

import numpy as np
from scipy.ndimage import gaussian_filter

sys.path.insert(0, "scripts")
from interior_composite_fit import (display_precurve, load_png, luma, q5,
                                    fmt, apply_curve_engine)

QUANTILES = [0.5, 1, 2, 5, 10, 17, 25, 38, 50, 62, 75, 83, 90, 95, 98, 99.5]


def fit(off_luma, ren_luma, max_slope, min_slope):
    x = np.percentile(ren_luma, QUANTILES)
    y = np.percentile(off_luma, QUANTILES)
    pts = []
    for xi, yi in zip(x, y):
        if not pts or xi - pts[-1][0] > 2e-3:
            pts.append([float(xi), float(yi)])
        else:
            pts[-1][1] = float(yi)
    for i in range(1, len(pts)):
        dx = pts[i][0] - pts[i - 1][0]
        dy = pts[i][1] - pts[i - 1][1]
        slope = min(max(dy / max(dx, 1e-6), min_slope), max_slope)
        pts[i][1] = min(max(pts[i - 1][1] + slope * dx, 0.0), 1.0)
    return pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("official")
    ap.add_argument("composite")
    ap.add_argument("--max-slope", type=float, default=2.6)
    ap.add_argument("--min-slope", type=float, default=0.5)
    a = ap.parse_args()

    import os
    meta = os.path.join(os.path.dirname(a.composite), "meta.txt")
    w, h, exposure, wb = 1920, 1061, 0.65, 0.7
    if os.path.exists(meta):
        v = open(meta).read().split()
        w, h = int(v[0]), int(v[1])
        exposure, wb = float(v[2]), float(v[3])
    comp = np.fromfile(a.composite, dtype=np.float32).reshape(h, w, 3)
    pre = display_precurve(comp.astype(np.float64), exposure, wb)
    print(f"composite {w}x{h} exposure={exposure} wb={wb}")
    print(f"precurve: {fmt(q5(pre))}")

    off = load_png(a.official)
    od = np.stack([gaussian_filter(off[..., c], 1.2) for c in range(3)], -1)
    print(f"official: {fmt(q5(off))}")
    pts = fit(luma(od).ravel(), luma(pre).ravel(), a.max_slope, a.min_slope)
    post = apply_curve_engine(pre, pts)
    print(f"fitted  : {fmt(q5(post))}")
    print("RENDER_CURVE=\"" + " ".join(f"{x:.3f},{y:.3f}" for x, y in pts) + "\"")


if __name__ == "__main__":
    main()
