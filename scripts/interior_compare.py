#!/usr/bin/env python3
"""Compare our Bistro interior render with an official reference plate.

Display-domain metrics (both inputs are PNGs): global Rec.601 luma
median/mean/percentiles, mean RGB, R/B, saturation, blown fraction, plus
semantic zone medians (red walls, wood, ceiling, floor, bar). The zones are
normalized rectangles calibrated to the official plate; with the PnP camera
the same rectangles cover the same surfaces in our render.

Usage:
  interior_compare.py <official.png> <render.png> [--plate 1|2]
                      [--sbs out.png] [--annotate out.png]

Exit code is always 0; this is a measurement tool, not a gate.
"""
import argparse
import numpy as np
from PIL import Image, ImageDraw

LUM = np.array([0.299, 0.587, 0.114])

# Normalized (x0, x1, y0, y1) rectangles on the official plate.
ZONES = {
    1: [
        ("ceiling",   0.500, 0.560, 0.015, 0.060),  # white plaster ceiling
        ("canopyWood", 0.180, 0.420, 0.145, 0.168),  # dark canopy fascia
        ("wallRight", 0.625, 0.680, 0.140, 0.205),  # red wall above picture
        ("wallLeft",  0.004, 0.035, 0.300, 0.430),  # red wall left of bar
        ("backbar",   0.230, 0.300, 0.220, 0.300),  # bottle shelves (dark wood)
        ("barFront",  0.242, 0.278, 0.525, 0.600),  # wood counter front
        ("floorFg",   0.350, 0.550, 0.820, 0.950),  # foreground tile floor
        ("chairsMid", 0.740, 0.850, 0.520, 0.600),  # wooden chair backs right
    ],
    2: [
        ("barTop",    0.100, 0.240, 0.760, 0.860),  # white marble counter
        ("barFront",  0.620, 0.760, 0.800, 0.900),  # wood counter fascia
        ("wallRight", 0.700, 0.760, 0.060, 0.140),  # red wall behind bar
        ("shelves",   0.260, 0.360, 0.030, 0.120),  # bottle shelf wood
        ("glass",     0.090, 0.130, 0.700, 0.760),  # empty glasses cluster
        ("menu",      0.010, 0.060, 0.280, 0.420),  # paper menu (warm white)
        ("jars",      0.545, 0.690, 0.545, 0.760),  # cookie/toffee jar bodies
        ("chairsRight", 0.930, 0.995, 0.600, 0.845),  # wooden stools right
        ("taps",      0.775, 0.850, 0.440, 0.580),  # brass beer taps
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


def stats(name, a):
    l = lum(a)
    rgb = a.reshape(-1, 3).mean(axis=0)
    p = np.percentile(l, [10, 25, 50, 75, 90])
    # High-frequency energy (display-domain): mean |dx|+|dy| x100 — a proxy
    # for texture crispness so mipmap/aniso A/Bs can be judged numerically.
    g = np.abs(np.diff(l, axis=1)).mean() + np.abs(np.diff(l, axis=0)).mean()
    print(f"[{name}] median={p[2]:.3f} mean={l.mean():.3f} "
          f"p10={p[0]:.3f} p25={p[1]:.3f} p75={p[3]:.3f} p90={p[4]:.3f} "
          f"blown={100 * (l > 0.98).mean():.2f}% "
          f"RGB=({rgb[0]:.3f},{rgb[1]:.3f},{rgb[2]:.3f}) "
          f"R/B={rgb[0] / max(rgb[2], 1e-9):.3f} sat={saturation(a):.3f} "
          f"grad={100 * g:.2f}")
    return l


def annotate(a, zones, path):
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    h, w = a.shape[:2]
    for name, x0, x1, y0, y1 in zones:
        box = [x0 * w, y0 * h, x1 * w, y1 * h]
        d.rectangle(box, outline=(0, 255, 0), width=3)
        d.text((box[0] + 4, box[1] + 3), name, fill=(0, 255, 0))
    im.save(path)
    print(f"annotated: {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("official")
    ap.add_argument("render")
    ap.add_argument("--plate", type=int, default=1, choices=(1, 2))
    ap.add_argument("--sbs")
    ap.add_argument("--annotate")
    ap.add_argument("--no-zones", action="store_true")
    args = ap.parse_args()

    off = load(args.official)
    ren = load(args.render)
    if off.shape != ren.shape:
        print(f"(resized render {ren.shape[1]}x{ren.shape[0]} -> "
              f"{off.shape[1]}x{off.shape[0]} for comparison only)")
        ren = np.asarray(
            Image.fromarray((np.clip(ren, 0, 1) * 255).astype(np.uint8))
            .resize((off.shape[1], off.shape[0]), Image.LANCZOS),
            dtype=np.float64) / 255.0
    stats("official", off)
    stats("render  ", ren)
    zones = ZONES[args.plate]
    print(f"{'zone':12s} {'official':>9s} {'render':>9s} {'ratio':>7s} "
          f"{'o_R/B':>6s} {'r_R/B':>6s} {'o_sat':>6s} {'r_sat':>6s}")
    for name, x0, x1, y0, y1 in zones:
        zo = zone(off, x0, x1, y0, y1)
        zr = zone(ren, x0, x1, y0, y1)
        mo = med(zo)
        mr = med(zr)
        rbo = zo[..., 0].mean() / max(zo[..., 2].mean(), 1e-9)
        rbr = zr[..., 0].mean() / max(zr[..., 2].mean(), 1e-9)
        print(f"{name:12s} {mo:9.3f} {mr:9.3f} {mr / max(mo, 1e-9):7.3f} "
              f"{rbo:6.3f} {rbr:6.3f} {saturation(zo):6.3f} {saturation(zr):6.3f}")
    if args.sbs:
        out = np.concatenate([off, ren], axis=1)
        Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)).save(args.sbs)
        print(f"side-by-side: {args.sbs}")
    if args.annotate:
        annotate(off, zones, args.annotate)


if __name__ == "__main__":
    main()
