#!/usr/bin/env python3
"""Per-material A/B of dumped composites against an official plate.

Masks each material by the gbuffer material IDs (same camera preset),
applies the display chain replica (WB gray-world + exposure + bloom + ACES
+ pow 1/2.2 + contrast curve) to a pre-display composite.f32, and reports
display-domain median/mean luminance per material for the official plate
and each composite.

Usage:
  material_ab.py <plate:1|2> <gbuffer.f32> <official.png> <composite.f32>...
"""
import sys
import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator

L = np.array([.299, .587, .114])
CTRL = [(0.072, 0.032), (0.085, 0.047), (0.101, 0.064), (0.129, 0.092),
        (0.156, 0.124), (0.186, 0.158), (0.217, 0.194), (0.274, 0.265),
        (0.330, 0.330), (0.383, 0.401), (0.470, 0.492), (0.519, 0.534),
        (0.557, 0.574), (0.596, 0.620), (0.676, 0.729), (0.917, 0.932)]
_cx = np.array([p[0] for p in CTRL])
_cy = np.array([p[1] for p in CTRL])
_CURVE = PchipInterpolator(_cx, _cy, extrapolate=False)


def curve(x):
    y = _CURVE(np.clip(x, 0, 1))
    return np.where(np.isnan(y), x, y)


def aces(x):
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return np.clip(x * (a * x + b) / (x * (c * x + d) + e), 0, 1)


def bloom(c, steps, gain, thresh, omega=0.65):
    Cl = c @ L
    m = Cl >= thresh
    b = np.zeros_like(c)
    b[m] = c[m] / np.power(Cl[m], omega)[:, None] - 1.0
    b = np.maximum(b, 0)
    h = np.array([0.0625, 0.25, 0.375, 0.25, 0.0625])
    k = np.outer(h, h)
    s = 1
    while s <= steps:
        blurred = np.zeros_like(b)
        for ky in range(-2, 3):
            for kx in range(-2, 3):
                w = k[ky + 2, kx + 2]
                blurred += w * np.roll(np.roll(b, s * ky, axis=0), s * kx, axis=1)
        b = blurred
        c = c + b * gain
        s *= 2
    return c


def display(comp, wb, exp, steps, gain, thresh):
    m = comp.reshape(-1, 3).mean(0)
    mL = m @ L
    gains = 1.0 + wb * (mL / m - 1.0)
    c = comp * gains * exp
    if steps > 0:
        c = bloom(c.copy(), steps, gain, thresh)
    c = aces(c)
    c = np.clip(c, 0, 1) ** (1 / 2.2)
    return curve(c)


def lum_stats(img, mask):
    l = img[mask] @ L
    if l.size == 0:
        return dict(n=0, med=0, mean=0, rgb=(0, 0, 0))
    return dict(n=int(l.size), med=float(np.median(l)), mean=float(l.mean()),
                rgb=tuple(float(v) for v in img[mask].mean(0)))


def main():
    plate = sys.argv[1]
    gbpath, offpath = sys.argv[2], sys.argv[3]
    comps = sys.argv[4:]

    off = np.asarray(Image.open(offpath).convert('RGB'), dtype=np.float64) / 255
    H, W = off.shape[:2]
    gb = np.fromfile(gbpath, dtype=np.float32).reshape(H, W, 17)
    ids = gb[..., 16].astype(int)

    names = {}
    for line in open('/tmp/mat_names.txt'):
        i, n = line.rstrip('\n').split(' ', 1)
        names[int(i)] = n

    want = ['Metal_Bronze_01', 'TransparentGlass', 'TransparentGlassWine',
            'Plates_Ceramic', 'MASTER_Interior_01_Brushed_Metal',
            'Paris_BarStool', 'Paris_Beertap', 'MASTER_Interior_01_Plaster2',
            'MASTER_Interior_01_Plaster_Red', 'MASTER_Interior_01_Wood',
            'ToffeeJar_Toffee', 'Paris_Ceiling_Lamp', 'Wall_Lamp',
            'MASTER_Interior_01_Material', 'Cutlery_chrome']
    rows = []
    for mid, name in names.items():
        if name not in want:
            continue
        mask = ids == mid
        if mask.sum() < 800:
            continue
        rows.append((mask.sum(), mid, name, mask))
    rows.sort(reverse=True)

    variants = []
    for p in comps:
        comp = np.fromfile(p, dtype=np.float32).reshape(H, W, 3).astype(np.float64)
        variants.append((p.split('/')[-2], display(comp, 0.25, 0.85, 8, 1/6, 1.0)))

    print(f'{"material":36s} {"px":>7s} ' +
          ' '.join(f'{n[:18]:>19s}' for n in ['official'] + [v[0] for v in variants]))
    for npx, mid, name, mask in rows:
        parts = []
        o = lum_stats(off, mask)
        parts.append(f'{o["med"]:.3f}/{o["mean"]:.3f}')
        for vn, vimg in variants:
            v = lum_stats(vimg, mask)
            parts.append(f'{v["med"]:.3f}/{v["mean"]:.3f}')
        print(f'{name[:36]:36s} {npx:7d} ' + ' '.join(f'{p:>19s}' for p in parts))
    # Second pass: mean RGB per material (hue check — same luma but wrong
    # chroma is a different defect than a brightness deficit).
    print()
    print(f'{"material RGB mean":36s} {"px":>7s} ' +
          ' '.join(f'{n[:18]:>20s}' for n in ['official'] + [v[0] for v in variants]))
    for npx, mid, name, mask in rows:
        parts = []
        o = lum_stats(off, mask)
        parts.append('{:.2f},{:.2f},{:.2f}'.format(*o['rgb']))
        for vn, vimg in variants:
            v = lum_stats(vimg, mask)
            parts.append('{:.2f},{:.2f},{:.2f}'.format(*v['rgb']))
        print(f'{name[:36]:36s} {npx:7d} ' + ' '.join(f'{p:>20s}' for p in parts))


if __name__ == '__main__':
    main()
