#!/usr/bin/env python3
"""Exterior delivery comparison: our frame vs an official bistro plate.

Two modes:
  --compact  one machine-readable line (sweep tables)
  default    full report: global stats, per-zone table (median ratio, R/B,
             sat) and TRUE PER-PIXEL agreement metrics (MAE / RMSE / PSNR /
             fraction of pixels inside tolerance) computed on the common
             canvas without resizing when sizes match.

Usage:
  exterior_compare.py <official.png> <render.png> [--plate 1|2] [--compact]
                      [--label NAME] [--sbs out.png]
"""
import argparse
import sys

import numpy as np
from PIL import Image

LUM = np.array([0.299, 0.587, 0.114])

# Normalized (x0, x1, y0, y1) rectangles on the official plate. Plate 1 =
# official_bistro_exterior1_daylight.png (street corner, PnP daylight pose).
ZONES = {
    1: [
        ("cobbleFg",    0.30, 0.70, 0.85, 1.00),  # sunlit cobblestone foreground
        ("facadeGreen", 0.20, 0.45, 0.15, 0.45),  # shaded green facade + trim
        ("leftFacade",  0.02, 0.18, 0.20, 0.55),  # far left storefront wall
        ("awning",      0.33, 0.55, 0.17, 0.28),  # red awning top
        ("topStrip",    0.30, 0.70, 0.00, 0.08),  # balcony / upper facade
        ("vespa",       0.46, 0.60, 0.52, 0.68),  # blue scooter
        ("rightStreet", 0.75, 0.95, 0.35, 0.85),  # sky-lit sidewalk right
        ("basket",      0.75, 0.88, 0.28, 0.42),  # hanging flower baskets
    ],
    2: [
        # official_bistro_exterior2_daylight.png (side street from the arcade
        # side, PnP plate-2 pose)
        ("whiteBldg",   0.02, 0.30, 0.10, 0.55),  # sunlit building, left
        ("facadeRight", 0.78, 0.98, 0.15, 0.60),  # green facade, right
        ("awningTop",   0.35, 0.75, 0.00, 0.12),  # awning underside strip
        ("streetMid",   0.30, 0.55, 0.45, 0.60),  # sunlit street distance
        ("tableFg",     0.25, 0.75, 0.72, 0.95),  # foreground wood table
        ("bottle",      0.15, 0.30, 0.38, 0.72),  # wine bottle silhouette
        ("flowerBox",   0.00, 0.18, 0.28, 0.50),  # roses left foreground
        ("bulb",        0.52, 0.62, 0.18, 0.30),  # big glowing string bulb
    ],
}


def load(p):
    return np.asarray(Image.open(p).convert("RGB"), dtype=np.float64) / 255.0


def lum(a):
    return a @ LUM


def zone(a, x0, x1, y0, y1):
    h, w = a.shape[:2]
    return a[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]


def med(a):
    return float(np.median(lum(a.reshape(-1, 3))))


def saturation(a):
    mx = a.max(axis=-1)
    mn = a.min(axis=-1)
    return float(np.mean((mx - mn) / np.maximum(mx, 1e-6)))


def rbg(a):
    rgb = a.reshape(-1, 3).mean(axis=0)
    return rgb[0] / max(rgb[2], 1e-9), rgb


def hf_flat(a):
    l = lum(a)
    from numpy.lib.stride_tricks import sliding_window_view
    win = sliding_window_view(np.pad(l, 2, mode="edge"), (5, 5))
    mu = win.mean(axis=(-2, -1))
    sd = win.std(axis=(-2, -1))
    flat = sd < 0.02
    if flat.sum() < 100:
        return float("nan")
    return float((np.abs(l - mu)[flat] / (mu[flat] + 1e-3)).mean())


def global_stats(name, a):
    l = lum(a)
    rb, rgb = rbg(a)
    p = np.percentile(l, [10, 25, 50, 75, 90])
    return dict(name=name, median=p[2], mean=float(l.mean()),
                p10=p[0], p25=p[1], p75=p[3], p90=p[4],
                blown=float((l > 0.98).mean() * 100), R_B=rb,
                sat=saturation(a), hf=hf_flat(a), rgb=rgb)


def pixel_metrics(off, ren):
    d = lum(off) - lum(ren)
    dc = np.abs(off - ren)
    mse = float(np.mean(d * d))
    psnr = float("inf") if mse == 0 else 10.0 * np.log10(1.0 / mse)
    return dict(mae=float(np.abs(d).mean()), rmse=float(np.sqrt(mse)),
                psnr=psnr,
                within5=float((np.abs(d) < 0.05).mean() * 100),
                within10=float((np.abs(d) < 0.10).mean() * 100),
                ch8=float((dc.max(axis=-1) * 255 <= 8).mean() * 100))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("official")
    ap.add_argument("render")
    ap.add_argument("--plate", type=int, default=1, choices=(1, 2))
    ap.add_argument("--compact", action="store_true")
    ap.add_argument("--label", default="render")
    ap.add_argument("--sbs", default=None)
    args = ap.parse_args()

    off = load(args.official)
    ren = load(args.render)
    same = off.shape == ren.shape
    if not same:
        ren = np.asarray(Image.fromarray(
            (np.clip(ren, 0, 1) * 255).astype(np.uint8)).resize(
            (off.shape[1], off.shape[0]), Image.LANCZOS), dtype=np.float64) / 255.0

    so = global_stats("official", off)
    sr = global_stats(args.label, ren)

    if args.compact:
        zr = []
        for name, x0, x1, y0, y1 in ZONES[args.plate]:
            mo = med(zone(off, x0, x1, y0, y1))
            mr = med(zone(ren, x0, x1, y0, y1))
            zr.append(f"{name}={mr / max(mo, 1e-9):.3f}")
        pm = pixel_metrics(off, ren) if same else None
        px = "" if pm is None else f" mae={pm['mae']:.4f} psnr={pm['psnr']:.2f}"
        print(f"{args.label:16s} med={sr['median']:.3f} mean={sr['mean']:.3f} "
              f"R/B={sr['R_B']:.3f} sat={sr['sat']:.3f} blown={sr['blown']:.2f}% "
              f"hf={sr['hf']:.4f} " + " ".join(zr) + px)
        return

    for s in (so, sr):
        print(f"[{s['name']:9s}] median={s['median']:.3f} mean={s['mean']:.3f} "
              f"p10={s['p10']:.3f} p25={s['p25']:.3f} p75={s['p75']:.3f} p90={s['p90']:.3f} "
              f"blown={s['blown']:.2f}% RGB=({s['rgb'][0]:.3f},{s['rgb'][1]:.3f},{s['rgb'][2]:.3f}) "
              f"R/B={s['R_B']:.3f} sat={s['sat']:.3f} hf_flat={s['hf']:.4f}")
    if same:
        pm = pixel_metrics(off, ren)
        print(f"per-pixel: MAE={pm['mae']:.4f} RMSE={pm['rmse']:.4f} PSNR={pm['psnr']:.2f}dB "
              f"|dluma|<0.05: {pm['within5']:.1f}% <0.10: {pm['within10']:.1f}% "
              f"maxchan<=8/255: {pm['ch8']:.1f}%")
    else:
        print("(render resized to official canvas; per-pixel metrics skipped)")
    print(f"{'zone':12s} {'official':>9s} {'render':>9s} {'ratio':>7s} "
          f"{'o_R/B':>6s} {'r_R/B':>6s} {'o_sat':>6s} {'r_sat':>6s}")
    for name, x0, x1, y0, y1 in ZONES[args.plate]:
        zo = zone(off, x0, x1, y0, y1)
        zr = zone(ren, x0, x1, y0, y1)
        mo, mr = med(zo), med(zr)
        print(f"{name:12s} {mo:9.3f} {mr:9.3f} {mr / max(mo, 1e-9):7.3f} "
              f"{rbg(zo)[0]:6.3f} {rbg(zr)[0]:6.3f} {saturation(zo):6.3f} {saturation(zr):6.3f}")
    if args.sbs:
        out = np.concatenate([off, ren], axis=1)
        Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)).save(args.sbs)
        print(f"side-by-side: {args.sbs}")


if __name__ == "__main__":
    main()
