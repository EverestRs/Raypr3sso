#!/usr/bin/env python3
"""Fit/validate RENDER_CURVE directly from a dumped linear composite.

The renderer's RENDER_DUMP_COMPOSITE=<dir> writes the pre-display composite
(linear RGB float32, exactly what tonemap/gammaCorrect consume) plus
meta.txt. This tool reproduces the display chain up to (and through) the
contrast curve:

  WB (gray-world Von Kries, strength) -> exposure -> ACES (Narkowicz)
  -> clamp -> pow(1/2.2) -> [sat=1 no-op] -> RENDER_CURVE (monotone cubic,
  1024 LUT, nearest index, hue-preserving scale)

Bloom/despeckle are spatial and skipped — they touch ~1% of pixels and do
not move global percentiles; the exact final PNG comes from the engine's
`repost` command with the fitted curve.

Usage:
  interior_composite_fit.py <official.png> <composite.f32> [--meta meta.txt]
                            [--fit] [--apply out.png]

Without --fit it just prints percentile tables (pre-curve, post-curve with
the RENDER_CURVE env value if set). With --fit it quantile-matches the luma
CDF to the (lightly denoised) official plate and prints the control list.
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

LUM = np.array([0.299, 0.587, 0.114])
QUANTILES = [0.5, 1, 2, 5, 10, 17, 25, 38, 50, 62, 75, 83, 90, 95, 98, 99.5]


def load_png(p):
    return np.asarray(Image.open(p).convert("RGB"), dtype=np.float64) / 255.0


def luma(img):
    return img @ LUM


def display_precurve(comp, exposure, wb_strength):
    """Engine order: tonemap (WB then exposure), then ACES+gamma."""
    img = comp.astype(np.float64).copy()
    if wb_strength > 0.0:
        mr, mg, mb = img[..., 0].mean(), img[..., 1].mean(), img[..., 2].mean()
        mlum = 0.299 * mr + 0.587 * mg + 0.114 * mb

        def gain(m):
            if m < 1e-8:
                return 1.0
            return 1.0 + wb_strength * (mlum / m - 1.0)

        img[..., 0] *= gain(mr)
        img[..., 1] *= gain(mg)
        img[..., 2] *= gain(mb)
        print(f"WB means=({mr:.3f},{mg:.3f},{mb:.3f}) "
              f"gains=({gain(mr):.4f},{gain(mg):.4f},{gain(mb):.4f})")
    img *= max(exposure, 1e-6)
    n = (img * (2.51 * img + 0.03)) / (img * (2.43 * img + 0.59) + 0.14)
    return np.clip(n, 0.0, 1.0) ** (1.0 / 2.2)


def parse_curve_env(text):
    pts = []
    for tok in text.split():
        try:
            x, y = tok.split(",")
            pts.append([float(x), float(y)])
        except ValueError:
            pass
    return pts


def curve_lut(pts):
    """Fritsch-Carlson monotone cubic, 1024 entries (image.cpp)."""
    xs = np.array([p[0] for p in pts], dtype=np.float64)
    ys = np.array([p[1] for p in pts], dtype=np.float64)
    n = len(xs)
    h = np.diff(xs)
    d = np.diff(ys) / h
    m = np.zeros(n)
    m[0], m[-1] = d[0], d[-2]
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0:
            m[i] = 0.0
        else:
            w1 = 2 * h[i - 1] + h[i]
            w2 = h[i - 1] + 2 * h[i]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    lut = np.zeros(1024)
    for i in range(1024):
        t = i / 1023.0
        seg = 0
        while seg < n - 2 and t > xs[seg + 1]:
            seg += 1
        hh = h[seg]
        s = (t - xs[seg]) / hh
        s2, s3 = s * s, s * s * s
        lut[i] = ((2 * s3 - 3 * s2 + 1) * ys[seg]
                  + (s3 - 2 * s2 + s) * hh * m[seg]
                  + (-2 * s3 + 3 * s2) * ys[seg + 1]
                  + (s3 - s2) * hh * m[seg + 1])
    return lut


def apply_curve_engine(img, pts):
    lut = curve_lut(pts)
    l = luma(img)
    idx = (np.clip(l, 0, 1) * 1023.0 + 0.5).astype(np.int64)
    idx = np.clip(idx, 0, 1023)
    lc = lut[idx]
    s = lc / np.maximum(l, 1e-6)
    return np.clip(img * s[..., None], 0, 1)


def q5(img):
    l = luma(img).ravel()
    p = np.percentile(l, [10, 25, 50, 75, 90])
    r, b = img[..., 0].mean(), img[..., 2].mean()
    sat = np.mean((img.max(axis=2) - img.min(axis=2))
                  / np.maximum(img.max(axis=2), 1e-6))
    return (np.array([p[0], p[1], p[2], p[3], p[4], l.mean(), r / b, sat]))


def fmt(st):
    return (f"p10={st[0]:.3f} p25={st[1]:.3f} p50={st[2]:.3f} "
            f"p75={st[3]:.3f} p90={st[4]:.3f} mean={st[5]:.3f} "
            f"R/B={st[6]:.3f} sat={st[7]:.3f}")


def fit(off_luma, ren_luma, max_slope=1.35, min_slope=0.65):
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
    ap.add_argument("--meta", default=None)
    ap.add_argument("--fit", action="store_true")
    ap.add_argument("--apply", default=None)
    ap.add_argument("--exposure", type=float, default=None)
    ap.add_argument("--wb", type=float, default=None)
    args = ap.parse_args()

    meta_path = args.meta or os.path.join(os.path.dirname(args.composite),
                                          "meta.txt")
    w = h = None
    exposure, wb = 0.85, 0.0
    if os.path.exists(meta_path):
        vals = open(meta_path).read().split()
        if len(vals) >= 5:
            w, h = int(vals[0]), int(vals[1])
            exposure, wb = float(vals[2]), float(vals[3])
    if args.exposure is not None:
        exposure = args.exposure
    if args.wb is not None:
        wb = args.wb
    comp = np.fromfile(args.composite, dtype=np.float32)
    if w is None:
        w = 1920
        h = len(comp) // 3 // w
    comp = comp[: w * h * 3].reshape(h, w, 3)
    print(f"composite {w}x{h} exposure={exposure} wb={wb}")

    pre = display_precurve(comp, exposure, wb)
    print(f"precurve: {fmt(q5(pre))}")

    off = load_png(args.official)
    if off.shape[:2] != (h, w):
        off = np.asarray(
            Image.fromarray((off * 255).astype(np.uint8))
            .resize((w, h), Image.LANCZOS), dtype=np.float64) / 255.0
    off_l = luma(off)
    off_dn = gaussian_filter(off_l, sigma=1.2)
    print(f"official: {fmt(q5(off))}")
    print(f"official (gauss1.2): percentiles "
          f"{np.percentile(off_dn, [10,25,50,75,90]).round(3)}")

    env_curve = os.environ.get("RENDER_CURVE", "").strip()
    if env_curve:
        pts_env = parse_curve_env(env_curve)
        if len(pts_env) >= 2:
            post = apply_curve_engine(pre, pts_env)
            print(f"env-curve ({len(pts_env)} pts): {fmt(q5(post))}")
            np_ = np.percentile(luma(post), [10, 25, 50, 75, 90])
            print(f"env-curve percentiles {np_.round(3)}")
            if args.apply and not args.fit:
                Image.fromarray((np.clip(post, 0, 1) * 255)
                                .astype(np.uint8)).save(args.apply)
                print(f"preview (cubic, no bloom/despeckle): {args.apply}")

    if args.fit:
        # Target = the luma CDF of the lightly denoised official plate;
        # fitting on the denoised plate avoids chasing grain (README 13.24).
        pts = fit(off_dn, luma(pre))
        curve = " ".join(f"{x:.3f},{y:.3f}" for x, y in pts)
        print(f'RENDER_CURVE="{curve}"')
        post = apply_curve_engine(pre, pts)
        print(f"fitted-curve: {fmt(q5(post))}")
        print(f"fitted percentiles {np.percentile(luma(post), [10,25,50,75,90]).round(3)}")
        if args.apply:
            Image.fromarray((np.clip(post, 0, 1) * 255)
                            .astype(np.uint8)).save(args.apply)
            print(f"preview (cubic, no bloom/despeckle): {args.apply}")


if __name__ == "__main__":
    sys.exit(main())
