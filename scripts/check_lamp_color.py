#!/usr/bin/env python3
"""Lantern glass (Emissive_StreetLight id12) color vs the official plate.
Usage: check_lamp_color.py <dir> [<dir> ...]
"""
import sys, os
import numpy as np
from PIL import Image

OFFICIAL = 'reference/official_bistro_exterior1_daylight.png'

def main(dirs):
    for d in dirs:
        meta = open(os.path.join(d, 'aov', 'meta.txt')).read().split()
        W, H = int(meta[0]), int(meta[1])
        mid = np.fromfile(os.path.join(d, 'aov', 'gbuffer.f32'),
                          dtype=np.float32).reshape(H, W, 17)[..., 16].astype(int)
        mk = mid == 12
        if mk.sum() == 0:
            print(f"{d}: id12 absent"); continue
        png = [f for f in os.listdir(d) if f.startswith('render_') and f.endswith('.png')][0]
        a = np.array(Image.open(os.path.join(d, png)).convert('RGB')).astype(np.float32) / 255.0
        off = np.array(Image.open(OFFICIAL).convert('RGB').resize((W, H), Image.BOX)).astype(np.float32) / 255.0
        def lum(c): return 0.299 * c[..., 0] + 0.587 * c[..., 1] + 0.114 * c[..., 2]
        for nm, img in (('official', off), ('ours', a)):
            c = img[mk]
            l = lum(c)
            core = c[l >= np.percentile(l, 80)]
            print(f"{os.path.basename(d):>18} {nm:>8}: mean=({c[:,0].mean():.3f},{c[:,1].mean():.3f},{c[:,2].mean():.3f}) "
                  f"R/G={c[:,0].mean()/max(c[:,1].mean(),1e-6):5.2f} R/B={c[:,0].mean()/max(c[:,2].mean(),1e-6):6.2f} | "
                  f"core20=({core[:,0].mean():.3f},{core[:,1].mean():.3f},{core[:,2].mean():.3f}) "
                  f"R/G={core[:,0].mean()/max(core[:,1].mean(),1e-6):5.2f} R/B={core[:,0].mean()/max(core[:,2].mean(),1e-6):6.2f} "
                  f"L={l.mean():.3f}")
        print()

if __name__ == '__main__':
    main(sys.argv[1:])