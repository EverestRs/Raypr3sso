#!/usr/bin/env python3
"""Per-zone material forensics from a RENDER_DUMPAOV=1 probe.

Loads gbuffer.f32 (17 floats/px: pos3 shapeNormal3 surfNormal3 baseColor3
rough metal spec opacity matID), the raw AOVs (rad_Dd/Ds/Id/Is) and the
official plate, and reports, for a normalized rectangle:

  - material-ID histogram with mean baseColor (linear) and median display luma
  - per-ID energy decomposition: share of Dd/Ds/Id/Is in the raw radiance
  - the official plate's median RGB / luma over the same rectangle

Usage: zone_forensics.py <aovdir> <official.png> x0 x1 y0 y1 [--names names.txt]
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image

L = np.array([0.299, 0.587, 0.114])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("aovdir")
    ap.add_argument("official")
    ap.add_argument("x0", type=float); ap.add_argument("x1", type=float)
    ap.add_argument("y0", type=float); ap.add_argument("y1", type=float)
    ap.add_argument("--names", default=None, help="file mapping matID name lines 'id name'")
    ap.add_argument("--display", default=None, help="render PNG for masked display-domain stats")
    ap.add_argument("--mat", default=None, help="comma list of material IDs for masked compare")
    a = ap.parse_args()

    meta = open(os.path.join(a.aovdir, "meta.txt")).read().split()
    w, h, spp = int(meta[0]), int(meta[1]), int(meta[2])

    def rd(name, ch):
        m = np.memmap(os.path.join(a.aovdir, name), dtype="float32", mode="r")
        return np.asarray(m).reshape(h, w, ch)

    gb = rd("gbuffer.f32", 17)
    ids = {k: rd(f"rad_{k}.f32", 3) for k in ("Dd", "Ds", "Id", "Is")}
    sun = np.asarray(rd("sunmask.f32", 1)[..., 0])

    x0, x1 = int(a.x0 * w), int(a.x1 * w)
    y0, y1 = int(a.y0 * h), int(a.y1 * h)
    sl = (slice(y0, y1), slice(x0, x1))

    g = gb[sl]; mid = g[..., 16].astype(np.int32)
    total = mid.size
    print(f"zone {w}x{h} px=({x0},{y0})-({x1},{y1}) ({total} px)")

    names = {}
    if a.names and os.path.exists(a.names):
        for line in open(a.names):
            parts = line.split(None, 1)
            if len(parts) == 2:
                try: names[int(parts[0])] = parts[1].strip()
                except ValueError: pass

    print(f"{'id':>4s} {'share':>7s} {'baseColor(lin)':>22s} {'rough':>6s} {'met':>5s} "
          f"{'Dd':>7s} {'Ds':>7s} {'Id':>7s} {'Is':>7s} {'sun%':>5s} {'luma':>6s} name")
    for mid_id in np.unique(mid):
        m = mid == mid_id
        share = m.mean()
        if share < 0.005:
            continue
        bc = g[m][:, 9:12].mean(axis=0)
        rg = g[m][..., 12].mean(); mt = g[m][..., 13].mean()
        lum = np.zeros(m.sum())
        parts = {}
        for k in ("Dd", "Ds", "Id", "Is"):
            v = ids[k][sl][m] @ L
            parts[k] = float(np.median(v))
            lum += np.clip(v, 0, None)
        tot = sum(parts.values()) + 1e-9
        smed = float(np.median(sun[sl][m])) * 100
        # display luma approx: sum of AOV luma medians (not exact post chain)
        print(f"{mid_id:>4d} {share * 100:6.1f}% "
              f"({bc[0]:.3f},{bc[1]:.3f},{bc[2]:.3f}) {rg:6.2f} {mt:5.2f} "
              f"{parts['Dd']:7.4f} {parts['Ds']:7.4f} {parts['Id']:7.4f} {parts['Is']:7.4f} "
              f"{smed:5.1f} {float(np.median(lum)):6.3f} {names.get(int(mid_id), '')}")

    off = np.asarray(Image.open(a.official).convert("RGB"), dtype=np.float64) / 255.0
    oh, ow = off.shape[:2]
    zo = off[int(a.y0 * oh):int(a.y1 * oh), int(a.x0 * ow):int(a.x1 * ow)]
    rgb = zo.reshape(-1, 3).mean(axis=0)
    zl = zo @ L
    print(f"official zone: median luma={np.median(zl):.3f} mean RGB=({rgb[0]:.3f},{rgb[1]:.3f},{rgb[2]:.3f}) "
          f"R/B={rgb[0] / max(rgb[2], 1e-9):.3f}")

    if a.display and a.mat:
        ren = np.asarray(Image.open(a.display).convert("RGB"), dtype=np.float64) / 255.0
        rh, rw = ren.shape[:2]
        # official sampled at the render's (smaller) grid so the gbuffer mask
        # lines up 1:1
        offR = np.asarray(Image.open(a.official).convert("RGB").resize(
            (rw, rh), Image.NEAREST), dtype=np.float64) / 255.0
        zr = ren[int(a.y0 * rh):int(a.y1 * rh), int(a.x0 * rw):int(a.x1 * rw)]
        zo2 = offR[int(a.y0 * rh):int(a.y1 * rh), int(a.x0 * rw):int(a.x1 * rw)]
        ids = [int(x) for x in a.mat.split(",")]
        m = np.isin(mid, ids)
        mo = (zo2 @ L)[m]
        mr = (zr @ L)[m]
        rob = zo2[m].reshape(-1, 3).mean(0)
        rrb = zr[m].reshape(-1, 3).mean(0)
        satf = lambda z: float(np.mean((z.max(-1) - z.min(-1)) / np.maximum(z.max(-1), 1e-6)))
        print(f"masked mat={ids} n={m.sum()} px: official med={np.median(mo):.3f} "
              f"render med={np.median(mr):.3f} ratio={np.median(mr) / max(np.median(mo), 1e-9):.3f} "
              f"o_R/B={rob[0] / max(rob[2], 1e-9):.3f} r_R/B={rrb[0] / max(rrb[2], 1e-9):.3f} "
              f"o_sat={satf(zo2[m]):.3f} r_sat={satf(zr[m]):.3f}")


if __name__ == "__main__":
    main()
