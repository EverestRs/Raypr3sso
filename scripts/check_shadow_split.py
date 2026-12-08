#!/usr/bin/env python3
"""Shadow/lit split comparison against the official plate.

Splits by our sunmask AOV (shadow < 0.1, lit > 0.5) and prints luma percentiles
plus the shadow/lit ratio. Usage: check_shadow_split.py <dir> [<dir> ...]
"""
import sys, os
import numpy as np
from PIL import Image

OFF = 'reference/official_bistro_exterior1_daylight.png'

def lum(a): return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]

def load(d):
    meta = open(os.path.join(d, 'aov', 'meta.txt')).read().split()
    W, H = int(meta[0]), int(meta[1])
    sun = np.fromfile(os.path.join(d, 'aov', 'sunmask.f32'), dtype=np.float32).reshape(H, W)
    png = [f for f in os.listdir(d) if f.startswith('render_') and f.endswith('.png')][0]
    our = np.array(Image.open(os.path.join(d, png)).convert('RGB')).astype(np.float32) / 255.0
    return sun, our, W, H

def row(name, l, mk):
    v = l[mk]
    return (f"{name:>12} {np.median(v):6.3f} {np.percentile(v,10):6.3f} "
            f"{np.percentile(v,25):6.3f} {np.percentile(v,75):6.3f} {v.mean():6.3f}")

def main(dirs):
    print(f"{'case':>14} | {'shadow p10':>10} {'p25':>6} {'p50':>6} {'p75':>6} {'mean':>6} "
          f"| {'lit mean':>8} | {'mean:lit/shad':>13}")
    for d in dirs:
        sun, our, W, H = load(d)
        off = np.array(Image.open(OFF).convert('RGB').resize((W, H), Image.BOX)).astype(np.float32) / 255.0
        lo, lp = lum(our), lum(off)
        sh, li = sun < 0.1, sun > 0.5
        ratio_u = lo[li].mean() / max(lo[sh].mean(), 1e-6)
        print(f"{os.path.basename(d):>14} | {np.percentile(lo[sh],10):10.3f} {np.percentile(lo[sh],25):6.3f} "
              f"{np.median(lo[sh]):6.3f} {np.percentile(lo[sh],75):6.3f} {lo[sh].mean():6.3f} "
              f"| {lo[li].mean():8.3f} | {ratio_u:13.2f}")
        if d == dirs[0]:
            print(f"{'  official':>14} | {np.percentile(lp[sh],10):10.3f} {np.percentile(lp[sh],25):6.3f} "
                  f"{np.median(lp[sh]):6.3f} {np.percentile(lp[sh],75):6.3f} {lp[sh].mean():6.3f} "
                  f"| {lp[li].mean():8.3f} | {lp[li].mean()/max(lp[sh].mean(),1e-6):13.2f}")

if __name__ == '__main__':
    main(sys.argv[1:])