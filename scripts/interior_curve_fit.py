#!/usr/bin/env python3
"""Fit a display-domain luma curve (RENDER_CURVE) by quantile matching.

Both inputs are display PNGs. For a grid of quantiles q, the curve maps the
render's luma quantile to the official plate's luma quantile, so after the
hue-preserving scale c' = c * LUT(l)/l the two luma CDFs line up. The output
is a Fritsch-Carlson monotone control-point list in the exact
`RENDER_CURVE="x,y x,y ..."` format (image.cpp parseContrastCurve).

Usage:
  interior_curve_fit.py <official.png> <render.png> [--apply out.png]
                        [--max-slope 1.35] [--min-slope 0.65]

Exit code is always 0; this is a measurement tool, not a gate.
"""
import argparse
import numpy as np
from PIL import Image

LUM = np.array([0.299, 0.587, 0.114])
# Dense enough for smooth interpolation, sparse enough that plateau noise in
# the CDF tails cannot make the curve fold.
QUANTILES = [0.5, 1, 2, 5, 10, 17, 25, 38, 50, 62, 75, 83, 90, 95, 98, 99.5]


def load(p):
    return np.asarray(Image.open(p).convert("RGB"), dtype=np.float64) / 255.0


def fit(off, ren, max_slope, min_slope):
    lo = (off @ LUM).ravel()
    lr = (ren @ LUM).ravel()
    x = np.percentile(lr, QUANTILES)
    y = np.percentile(lo, QUANTILES)
    pts = []
    for xi, yi in zip(x, y):
        if not pts or xi - pts[-1][0] > 2e-3:
            pts.append([float(xi), float(yi)])
        else:
            pts[-1][1] = float(yi)  # keep the later (official) target
    # Clamp slopes between consecutive anchors (quantile noise protection).
    for i in range(1, len(pts)):
        dx = pts[i][0] - pts[i - 1][0]
        dy = pts[i][1] - pts[i - 1][1]
        s = dy / max(dx, 1e-6)
        s = min(max(s, min_slope), max_slope)
        pts[i][1] = min(max(pts[i - 1][1] + s * dx, 0.0), 1.0)
    return pts


def apply_curve(img, pts):
    xs = np.array([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    lut_x = np.linspace(0, 1, 1024)
    lut_y = np.interp(lut_x, xs, ys)  # piecewise-linear preview (engine: cubic)
    l = img @ LUM
    lc = np.interp(np.clip(l, 0, 1), lut_x, lut_y)
    s = lc / np.maximum(l, 1e-6)
    out = np.clip(img * s[..., None], 0, 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("official")
    ap.add_argument("render")
    ap.add_argument("--apply")
    ap.add_argument("--max-slope", type=float, default=1.35)
    ap.add_argument("--min-slope", type=float, default=0.65)
    args = ap.parse_args()

    off = load(args.official)
    ren = load(args.render)
    if off.shape != ren.shape:
        print(f"(resize render {ren.shape[1]}x{ren.shape[0]} -> "
              f"{off.shape[1]}x{off.shape[0]})")
        ren = np.asarray(
            Image.fromarray((ren * 255).astype(np.uint8))
            .resize((off.shape[1], off.shape[0]), Image.LANCZOS),
            dtype=np.float64) / 255.0

    pts = fit(off, ren, args.max_slope, args.min_slope)
    curve = " ".join(f"{x:.3f},{y:.3f}" for x, y in pts)
    print(f"RENDER_CURVE=\"{curve}\"")

    def q(a):
        l = (a @ LUM).ravel()
        p = np.percentile(l, [10, 25, 50, 75, 90])
        return (f"median={p[2]:.3f} p10={p[0]:.3f} p25={p[1]:.3f} "
                f"p75={p[3]:.3f} p90={p[4]:.3f}")

    print(f"official: {q(off)}")
    print(f"render  : {q(ren)}")
    prev = apply_curve(ren, pts)
    print(f"curve'd : {q(prev)}")
    if args.apply:
        Image.fromarray((np.clip(prev, 0, 1) * 255).astype(np.uint8)).save(args.apply)
        print(f"preview (linear interp): {args.apply}")


if __name__ == "__main__":
    main()
