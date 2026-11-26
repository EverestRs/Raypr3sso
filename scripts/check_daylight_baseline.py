#!/usr/bin/env python3
"""Daylight visual baseline guard (2026-11-26, foliage P0/P1 state).

Renders after this date must not look WORSE than the committed baselines:
the P0/P1/P2/P3 foliage passes plus the quantile-mapped daylight tone curve.
The canvas is picked from the input width: <1600 px uses the 480x265 preview
baseline, >=1600 px uses the native 1920x1061 delivery baseline (the tone
differs by resolution because the AO pass uses a pixel radius).

Usage: python3 -I scripts/check_daylight_baseline.py <render.png>

The candidate is resized to the baseline canvas. The official plate is NOT
needed: its metrics are frozen in the baseline JSON. Gates are one-sided
where "better" has a clear direction (more leaf saturation, less highlight
glow), two-sided for global tone.
"""
import json
import os
import sys

import numpy as np
from PIL import Image

# Preview frames are graded at 480x265 (the calibration canvas); delivery
# frames at 1920x1061. The tone differs by resolution because the AO pass
# uses a PIXEL radius (12 px covers 4x more world area at 480 than at 1920),
# so each canvas has its own committed baseline.
PREVIEW = (480, 265)
DELIVERY = (1920, 1061)
ZONES = {
    "cobbleFg":    (0.30, 0.70, 0.85, 1.00),
    "facadeGreen": (0.20, 0.45, 0.15, 0.45),
    "awning":      (0.33, 0.55, 0.17, 0.28),
    "topStrip":    (0.30, 0.70, 0.00, 0.08),
    "vespa":       (0.46, 0.60, 0.52, 0.68),
}
BASKETS = {"bR": (0.735, 0.855, 0.265, 0.415), "bL": (0.235, 0.335, 0.235, 0.385)}
WEIGHTS = np.array([0.2126, 0.7152, 0.0722])

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path, size):
    im = Image.open(path).convert("RGB")
    if im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def metrics(a):
    H, W = a.shape[:2]
    l = a @ WEIGHTS
    r = a.reshape(-1, 3)
    rgb = np.median(r, 0)
    out = {
        "median": float(np.median(l)),
        "mean": float(l.mean()),
        "p10": float(np.percentile(l, 10)),
        "p25": float(np.percentile(l, 25)),
        "p75": float(np.percentile(l, 75)),
        "rb": float(rgb[0] / max(rgb[2], 1e-6)),
        "blown": float((r.min(1) > 0.98).mean()),
        "zones": {},
        "baskets": {},
    }
    for name, (x0, x1, y0, y1) in ZONES.items():
        z = l[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)]
        out["zones"][name] = float(np.median(z))
    for name, (x0, x1, y0, y1) in BASKETS.items():
        z = a[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)]
        mx, mn = z.max(2), z.min(2)
        sat = (mx - mn) / np.maximum(mx, 1e-6)
        green = (z[..., 1] > z[..., 0] + 0.04) & (z[..., 1] > z[..., 2] + 0.04)
        out["baskets"][name] = {
            "sat": float(sat.mean()),
            "green": float(green.mean()),
            "glow": float((z[..., 1] > 0.6).mean()),
        }
    return out


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    width = Image.open(sys.argv[1]).size[0]
    delivery = width >= 1600
    size = DELIVERY if delivery else PREVIEW
    name = "daylight_baseline_1920.json" if delivery else "daylight_baseline.json"
    base = json.load(open(os.path.join(HERE, name)))
    bm = base["metrics"]
    tol = base["tolerance"]
    got = metrics(load(sys.argv[1], size))

    fails = []

    def gate(name, value, lo=None, hi=None):
        ok = (lo is None or value >= lo) and (hi is None or value <= hi)
        print(f"  {'PASS' if ok else 'FAIL'}  {name:<22} {value:.4f}"
              + (f"  (>= {lo:.4f})" if lo is not None else "")
              + (f"  (<= {hi:.4f})" if hi is not None else ""))
        if not ok:
            fails.append(name)

    print(f"baseline: {base['date']} {'delivery 1920x1061' if delivery else 'preview 480x265'} {base['settings']}")
    print("global (two-sided):")
    for k in ("median", "mean", "p10"):
        gate(k, got[k], bm[k] - tol["global_luma"], bm[k] + tol["global_luma"])
    for k in ("p25", "p75"):
        gate(k, got[k], bm[k] - 1.5 * tol["global_luma"], bm[k] + 1.5 * tol["global_luma"])
    gate("blown", got["blown"], hi=bm["blown"] + tol["blown"])

    print("zones (two-sided):")
    for k, v in bm["zones"].items():
        t = tol["zone_gi"] if k in ("facadeGreen", "vespa") else tol["zone"]
        gate(k, got["zones"][k], v - t, v + t)

    print("hanging baskets (better = more sat/green, less glow):")
    for k, v in bm["baskets"].items():
        gate(f"{k}.sat", got["baskets"][k]["sat"], lo=v["sat"] - tol["basket_sat"])
        gate(f"{k}.green", got["baskets"][k]["green"], lo=v["green"] - tol["basket_green"])
        gate(f"{k}.glow", got["baskets"][k]["glow"], hi=v["glow"] + tol["basket_glow"])

    print(f"info: R/B {got['rb']:.3f} (baseline {bm['rb']:.3f}; known warm residual, not gated)")
    if fails:
        print(f"REGRESSION: {len(fails)} metric(s) out of tolerance: {', '.join(fails)}")
        return 1
    print(f"OK: candidate is not worse than the {base['date']} "
          f"{'delivery' if delivery else 'preview'} baseline")
    return 0


if __name__ == "__main__":
    sys.exit(main())
