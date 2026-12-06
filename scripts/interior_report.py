#!/usr/bin/env python3
"""One-shot delivery report: our interior frame vs an official plate.

Writes, into --outdir:
  sbs.png           official | render side by side
  annot.png         zone rectangles drawn on the official plate
  crop_<zone>.png   1:1 pairs (official | render) for every zone
and prints:
  global stats, the zone table (median / R:B / saturation per side) plus a
  per-zone detail table: high-frequency energy (1px) and mid-band energy
  (2-8px, Gaussian) for official raw, official denoised (grain removed) and
  render, so tone and texture quality can be judged apart from MC grain.

Usage:
  interior_report.py <official.png> <render.png> --plate 1|2 --outdir DIR [--tag p1]
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from interior_compare import ZONES, load, lum, med, saturation, zone


def hf(a):
    l = a @ np.array([0.299, 0.587, 0.114])
    lap = (4 * l[1:-1, 1:-1] - l[:-2, 1:-1] - l[2:, 1:-1]
           - l[1:-1, :-2] - l[1:-1, 2:])
    return float(np.mean(np.abs(lap)))


def midband(a):
    l = a @ np.array([0.299, 0.587, 0.114])
    return float(np.mean(np.abs(gaussian_filter(l, 4.0) - gaussian_filter(l, 1.0))))


def denoise(a):
    return np.stack([gaussian_filter(a[..., c], 1.2) for c in range(3)], -1)


def crop_pair(off, ren, x0, x1, y0, y1):
    co = (np.clip(off[int(y0 * off.shape[0]):int(y1 * off.shape[0]),
                      int(x0 * off.shape[1]):int(x1 * off.shape[1])], 0, 1) * 255).astype(np.uint8)
    cr = (np.clip(ren[int(y0 * ren.shape[0]):int(y1 * ren.shape[0]),
                      int(x0 * ren.shape[1]):int(x1 * ren.shape[1])], 0, 1) * 255).astype(np.uint8)
    h = min(co.shape[0], cr.shape[0])
    gap = np.full((h, 4, 3), 255, np.uint8)
    return np.concatenate([co[:h], gap, cr[:h]], axis=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("official")
    ap.add_argument("render")
    ap.add_argument("--plate", type=int, default=1, choices=(1, 2))
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    tag = (args.tag + "_") if args.tag else ""

    off = load(args.official)
    ren = load(args.render)
    if off.shape != ren.shape:
        print(f"(resizing render to plate {off.shape[1]}x{off.shape[0]})")
        ren = np.asarray(
            Image.fromarray((np.clip(ren, 0, 1) * 255).astype(np.uint8))
            .resize((off.shape[1], off.shape[0]), Image.LANCZOS),
            dtype=np.float64) / 255.0
    offd = denoise(off)

    def gstats(name, a):
        l = lum(a)
        rgb = a.reshape(-1, 3).mean(axis=0)
        p = np.percentile(l, [10, 25, 50, 75, 90])
        print(f"[{name}] median={p[2]:.3f} mean={l.mean():.3f} "
              f"p10={p[0]:.3f} p25={p[1]:.3f} p75={p[3]:.3f} p90={p[4]:.3f} "
              f"blown={100 * (l > 0.98).mean():.2f}% "
              f"R/B={rgb[0] / max(rgb[2], 1e-9):.3f} sat={saturation(a):.3f}")

    gstats("official", off)
    gstats("off-blur", offd)
    gstats("render  ", ren)

    zones = ZONES[args.plate]
    print(f"\n{'zone':12s} {'off':>7s} {'offd':>7s} {'ren':>7s} {'r/offd':>7s} "
          f"{'o_R/B':>6s} {'r_R/B':>6s} {'o_sat':>6s} {'r_sat':>6s} "
          f"{'hf_o':>6s} {'hf_r':>6s} {'mid_o':>6s} {'mid_b':>6s} {'mid_r':>6s}")
    for name, x0, x1, y0, y1 in zones:
        zo, zb, zr = zone(off, x0, x1, y0, y1), zone(offd, x0, x1, y0, y1), zone(ren, x0, x1, y0, y1)
        mo, mb, mr = med(zo), med(zb), med(zr)
        rbo = zo[..., 0].mean() / max(zo[..., 2].mean(), 1e-9)
        rbr = zr[..., 0].mean() / max(zr[..., 2].mean(), 1e-9)
        print(f"{name:12s} {mo:7.3f} {mb:7.3f} {mr:7.3f} {mr / max(mb, 1e-9):7.3f} "
              f"{rbo:6.3f} {rbr:6.3f} {saturation(zo):6.3f} {saturation(zr):6.3f} "
              f"{hf(zo):6.3f} {hf(zr):6.3f} {midband(zo):6.4f} {midband(zb):6.4f} "
              f"{midband(zr):6.4f}")
        Image.fromarray(crop_pair(off, ren, x0, x1, y0, y1)).save(
            os.path.join(args.outdir, f"{tag}crop_{name}.png"))

    out = np.concatenate([off, ren], axis=1)
    Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)).save(
        os.path.join(args.outdir, f"{tag}sbs.png"))
    im = Image.fromarray((np.clip(off, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    h, w = off.shape[:2]
    for name, x0, x1, y0, y1 in zones:
        d.rectangle([x0 * w, y0 * h, x1 * w, y1 * h], outline=(0, 255, 0), width=3)
        d.text((x0 * w + 4, y0 * h + 3), name, fill=(0, 255, 0))
    im.save(os.path.join(args.outdir, f"{tag}annot.png"))
    print(f"\nartifacts in {args.outdir}: {tag}sbs.png, {tag}annot.png, {tag}crop_*.png")


if __name__ == "__main__":
    main()
