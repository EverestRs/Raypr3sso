#!/usr/bin/env python3
"""Regenerate scripts/daylight_baseline_1920.json from the final delivery
frames (intentional tone change 2026-12-07, exterior alignment round).

Usage: regen_daylight_baseline.py <p1.png> <p2.png>
Keeps the schema of check_daylight_baseline.py (metrics/official/tolerance)
and adds the plate-2 block under "plate2" for the same tooling to extend.
"""
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image

WEIGHTS = np.array([0.2126, 0.7152, 0.0722])
ZONES = {
    "cobbleFg":    (0.30, 0.70, 0.85, 1.00),
    "facadeGreen": (0.20, 0.45, 0.15, 0.45),
    "awning":      (0.33, 0.55, 0.17, 0.28),
    "topStrip":    (0.30, 0.70, 0.00, 0.08),
    "vespa":       (0.46, 0.60, 0.52, 0.68),
}
BASKETS = {"bR": (0.735, 0.855, 0.265, 0.415), "bL": (0.235, 0.335, 0.235, 0.385)}


def load(path, size):
    im = Image.open(path).convert("RGB")
    if im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def metrics(a):
    l = a @ WEIGHTS
    H, W = l.shape
    out = {"median": float(np.median(l)), "mean": float(l.mean()),
           "p10": float(np.percentile(l, 10)), "p25": float(np.percentile(l, 25)),
           "p75": float(np.percentile(l, 75)),
           "rb": float(a[..., 0].mean() / a[..., 2].mean()),
           "blown": float((l > 0.98).mean())}
    out["zones"] = {k: float(np.median(l[int(y0*H):int(y1*H), int(x0*W):int(x1*W)]))
                    for k, (x0, x1, y0, y1) in ZONES.items()}
    out["baskets"] = {}
    for k, (x0, x1, y0, y1) in BASKETS.items():
        z = a[int(y0*H):int(y1*H), int(x0*W):int(x1*W)]
        lum = z @ WEIGHTS
        mx, mn = z.max(-1), z.min(-1)
        out["baskets"][k] = {
            "sat": float(np.mean((mx - mn) / np.maximum(mx, 1e-6))),
            "green": float((z[..., 1] - (z[..., 0] + z[..., 2]) / 2)[lum > 0.15].mean())
                     if (lum > 0.15).any() else 0.0,
            "glow": float((lum > 0.6).mean()),
        }
    return out


def main():
    p1, p2 = sys.argv[1], sys.argv[2]
    size = (1920, 1061)
    our = load(p1, size)
    off1 = load('reference/official_bistro_exterior1_daylight.png', size)
    off2 = load('reference/official_bistro_exterior2_daylight.png', size)
    r2 = load(p2, size)
    path = 'scripts/daylight_baseline_1920.json'
    d = json.load(open(path))
    d["date"] = "2026-12-07"
    d["settings"]["note"] = ("2026-12-07 exterior alignment round: per-material "
                             "RENDER_MAT_* indirect/albedo, sky 3.0 cool tint, "
                             "indirect 0.42, cool sun tint, WB 0.7, split warm 0.04, "
                             "grain 6, quantile curve refit on the delivery composite.")
    d["settings"]["rig"].update({"indirect_scale": 0.42, "streetlight_metal_gain": 0.50,
                                 "wb_strength": 0.7, "split_warm": 0.04,
                                 "sky_scale": 3.0, "sky_tint": [0.82, 0.94, 1.18],
                                 "grain": 6})
    d["settings"]["foliage"]["albedo"] = 0.32
    d["metrics"] = metrics(our)
    d["official"] = metrics(off1)
    d["plate2"] = {"ours": metrics(r2), "official": metrics(off2)}
    json.dump(d, open(path, 'w'), indent=2)
    print("updated", path)
    for k in ("median", "mean", "p10", "p25", "p75", "rb", "blown"):
        print(f"  {k:7s} ours={d['metrics'][k]:.4f} official={d['official'][k]:.4f}")


if __name__ == "__main__":
    main()
