#!/usr/bin/env python3
"""Daylight exposure + luma-curve recalibration (2026-11-26).

The 2026-11-25 calibration ran on the old rig (blue sky tint, no blocker, lamps
on, neon foliage). The rig changed (neutral sky, blocker, lamp/foliage knobs),
so exposure and the display curve must be re-fitted against the official plate.

Method (same shape as the 11-25 sweep, but with the NEW rig):
  1. Render the PnP pose at 480x265/320spp with the daylight preset rig but
     curve OFF and split-tone OFF, for a few exposures.
  2. Offline: apply a monotone 9-knot luma curve to each base frame (the
     display-domain operation RENDER_CURVE performs: hue-preserving scale along
     the pixel's own luma) and optimize the knots + exposure against the
     official plate's global stats and zone medians.
  3. Print the winning exposure + RENDER_CURVE string for scene_presets.h.

Usage: python3 -I scripts/calib_daylight_uvfix.py
Outputs: output_gpu/calib_v2/base_e<exp>/render.png, result.json, fit.txt
"""
import json, os, subprocess, sys
import numpy as np
from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "build/Raypr3sso")
OUT = os.path.join(REPO, "output_gpu/calib_v2")
OFFICIAL = os.path.join(REPO, "reference/official_bistro_exterior1_daylight.png")
W, H, SPP = 480, 265, 320
EXPOSURES = [0.55, 0.65, 0.75, 0.85]
KNOTS_X = [0.0, 0.08, 0.16, 0.25, 0.35, 0.5, 0.65, 0.8, 1.0]
ZONES = {
    "cobbleFg":    (0.30, 0.70, 0.85, 1.00),
    "facadeGreen": (0.20, 0.45, 0.15, 0.45),
    "awning":      (0.33, 0.55, 0.17, 0.28),
    "topStrip":    (0.30, 0.70, 0.00, 0.08),
    "vespa":       (0.46, 0.60, 0.52, 0.68),
}


def render(exposure):
    outdir = os.path.join(OUT, f"base_e{exposure:.2f}")
    if os.path.exists(os.path.join(outdir, "render.png")):
        return os.path.join(outdir, "render.png")
    os.makedirs(outdir, exist_ok=True)
    script = "\n".join([
        "preset daylight rig",
        "create model bext models/Bistro_v5_2 BistroExterior.fbx "
        "models/Bistro_v5_2/qwantani_azm55_4k.hdr",
        "create args a1", str(W), str(H), str(SPP), "12", f"{exposure:.4f}",
        "-23.011794 6.429860 -0.190645",
        "0.965115 -0.260518 0.026140", "37.8505", outdir,
        "render bext a1 gpu", "exit", "",
    ])
    env = dict(os.environ)
    # Curve and split-tone off for the fit (the plate has neither); the rig
    # values are overridden by these explicit, empty/zero values.
    env["RENDER_CURVE"] = ""
    env["RENDER_SPLIT_WARM"] = "0"
    env["RENDER_SPLIT_COOL"] = "0"
    r = subprocess.run([BIN], cwd=REPO, env=env, input=script,
                       capture_output=True, text=True)
    pngs = sorted(p for p in os.listdir(outdir) if p.endswith(".png"))
    if not pngs:
        sys.stderr.write(r.stdout[-1500:] + r.stderr[-3000:])
        raise RuntimeError("render produced no PNG")
    os.replace(os.path.join(outdir, pngs[-1]), os.path.join(outdir, "render.png"))
    return os.path.join(outdir, "render.png")


def load(p, size=(W, H)):
    im = Image.open(p).convert("RGB")
    if im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def luma(a):
    return a @ np.array([0.2126, 0.7152, 0.0722])


# The ENGINE applies RENDER_CURVE to Rec.601 luma with a Fritsch-Carlson
# monotone-cubic LUT (src/image.cpp parseContrastCurve). The first version of
# this script fit with LINEAR interpolation and Rec.709 luma, which
# mis-predicted the steep 0.16->0.25 segment by +0.06 at the awning
# (validation 0.257 vs predicted 0.192). Keep both in lockstep.
def luma601(a):
    return a @ np.array([0.299, 0.587, 0.114])


def apply_curve(a, lut):
    l = np.clip(luma601(a), 0.0, 1.0)
    idx = np.clip(l * 1023.0 + 0.5, 0, 1023).astype(np.int32)
    lc = lut[idx]
    s = lc / np.maximum(l, 1e-6)
    return np.clip(a * s[..., None], 0.0, 1.0)


def curve_lut(ys, n=1024):
    """Engine-identical Fritsch-Carlson monotone cubic on KNOTS_X."""
    xs = np.array(KNOTS_X, dtype=np.float64)
    y = np.array(ys, dtype=np.float64)
    h = np.diff(xs)
    d = np.diff(y) / h
    m = np.zeros(len(xs))
    m[0], m[-1] = d[0], d[-2]
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] <= 0:
            m[i] = 0.0
        else:
            w1, w2 = 2 * h[i - 1] + h[i], h[i - 1] + 2 * h[i]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    t = np.linspace(0.0, 1.0, n)
    seg = np.clip(np.searchsorted(xs, t, side="right") - 1, 0, len(xs) - 2)
    hh = h[seg]
    s = (t - xs[seg]) / hh
    s2, s3 = s * s, s * s * s
    return ((2 * s3 - 3 * s2 + 1) * y[seg]
            + (s3 - 2 * s2 + s) * hh * m[seg]
            + (-2 * s3 + 3 * s2) * y[seg + 1]
            + (s3 - s2) * hh * m[seg + 1])


def global_stats(a):
    r = a.reshape(-1, 3)
    l = luma(a)
    med = float(np.median(l))
    mean = float(l.mean())
    p90 = float(np.percentile(l, 90))
    p99 = float(np.percentile(l, 99))
    blown = float((r.min(1) > 0.98).mean())
    rgbmed = np.median(r, 0)
    rb = float(rgbmed[0] / max(rgbmed[2], 1e-6))
    pct = {q: float(np.percentile(l, q)) for q in (5, 10, 25, 75)}
    return dict(median=med, mean=mean, p90=p90, p99=p99, blown=blown, rb=rb,
                pct=pct)


def zone_lumas(a):
    h, w, _ = a.shape
    out = {}
    for name, (x0, x1, y0, y1) in ZONES.items():
        z = a[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        out[name] = float(np.median(luma(z)))
    return out


def score(a, off_g, off_z):
    g = global_stats(a)
    z = zone_lumas(a)
    # Global terms: brightness + highlight tail + white balance.
    e = 0.0
    e += 3.0 * abs(g["median"] - off_g["median"]) / off_g["median"]
    e += 2.0 * abs(g["mean"] - off_g["mean"]) / off_g["mean"]
    e += 1.0 * abs(g["p90"] - off_g["p90"])
    e += 1.0 * abs(g["p99"] - off_g["p99"])
    e += 3.0 * max(0.0, g["blown"] - 0.003)          # keep blown near the plate
    e += 2.0 * abs(g["rb"] - off_g["rb"]) / off_g["rb"]
    # Histogram shape: without these the optimizer crushes the shadows to a
    # near-black floor (p10 0.026 vs the plate's 0.083) while matching the
    # median/zone medians — the arcade reads as a black hole.
    for q, v in g["pct"].items():
        e += 2.0 * abs(v - off_g["pct"][q])
    # Zone medians (the facade/vespa residual is a GI issue, down-weight it).
    for name, v in z.items():
        wgt = 0.5 if name in ("facadeGreen", "vespa") else 1.0
        e += wgt * abs(v - off_z[name]) / max(off_z[name], 1e-3)
    return e, g, z


def quantile_curve(base, official, knots_x):
    """1D optimal-transport grade: map the base frame's luma CDF onto the
    official plate's luma distribution, sampled at the knot positions.

    Same scene + same camera means the *content* is identical, so this is the
    principled tone curve (and it cannot degenerate into the flat plateaus the
    7-knot optimizer buys to satisfy percentile constraints). Split-tone is
    off in the bases, so the delivery render sits a few % warmer in sun.
    """
    lr = np.sort(luma601(base).ravel())
    lo = np.sort(luma601(official).ravel())
    cdf = np.searchsorted(lr, np.array(knots_x, dtype=np.float64)) / lr.size
    ys = np.interp(cdf, np.linspace(0.0, 1.0, lo.size), lo)
    ys[0], ys[-1] = 0.0, 1.0
    return np.maximum.accumulate(np.clip(ys, 0.0, 1.0))


def main():
    from scipy.optimize import minimize
    os.makedirs(OUT, exist_ok=True)
    off = load(OFFICIAL)
    off_g = global_stats(off)
    off_z = zone_lumas(off)
    print("official:", json.dumps(off_g, indent=None), off_z)

    bases = {}
    for e in EXPOSURES:
        print(f"[calib] rendering exposure {e}...", flush=True)
        bases[e] = load(render(e))

    best = None
    for e, a in bases.items():
        def obj(z):
            # z = interior y knots; monotone via cumulative softplus-safe
            ys = [0.0] + list(np.maximum.accumulate(np.abs(z))) + [1.0]
            ys = np.clip(ys, 0.0, 1.0)
            ys = np.maximum.accumulate(ys)
            lut = curve_lut(ys)
            s, g, zz = score(apply_curve(a, lut), off_g, off_z)
            # Curvature penalty: without it the optimizer buys percentile
            # matches with flat plateaus (e.g. 0.25-0.5 -> 0.366), which
            # collapse midtone texture contrast.
            s += 2.0 * float(np.sum(np.diff(np.array(ys), 2) ** 2))
            return s
        z0 = np.array([0.02, 0.11, 0.29, 0.38, 0.39, 0.75, 0.85])
        res = minimize(obj, z0, method="Nelder-Mead",
                       options=dict(maxiter=4000, xatol=1e-4, fatol=1e-6))
        ys = [0.0] + list(np.maximum.accumulate(np.abs(res.x))) + [1.0]
        ys = np.clip(np.maximum.accumulate(np.clip(ys, 0.0, 1.0)), 0.0, 1.0)
        s, g, z = score(apply_curve(a, curve_lut(ys)), off_g, off_z)
        print(f"[calib] exposure {e}: score {s:.4f}  median {g['median']:.3f} "
              f"(off {off_g['median']:.3f})  rb {g['rb']:.3f} (off {off_g['rb']:.3f})",
              flush=True)
        if best is None or s < best[0]:
            best = (s, e, ys, g, z)

    s, e, ys, g, z = best
    curve = " ".join(f"{x:g},{y:.5f}".rstrip("0").rstrip(".") for x, y in zip(KNOTS_X, ys))
    result = dict(score=s, exposure=e,
                  curve=curve, knots_x=KNOTS_X, knots_y=list(ys),
                  achieved=g, zones=z)
    with open(os.path.join(OUT, "result.json"), "w") as f:
        json.dump(result, f, indent=2)
    lines = [
        "DAYLIGHT RECALIBRATION (2026-11-26, new rig: neutral sky, blocker, lamp/foliage knobs)",
        f"official: {json.dumps(off_g)}",
        f"zones   : {json.dumps(off_z)}",
        f"BEST exposure={e:.4f} score={s:.4f}",
        f"RENDER_CURVE={curve}",
        f"achieved: {json.dumps(g)}",
        f"zones   : {json.dumps(z)}",
    ]

    # Quantile-mapped candidate (the installed deliverable): the optimizer's
    # 7 free knots overfit the percentile terms into flat plateaus; the 1D
    # optimal-transport curve matches the same histogram without degenerate
    # segments. Reported alongside for comparison; the preset carries this one.
    qbest = None
    for ex, a in bases.items():
        qy = quantile_curve(a, off, KNOTS_X)
        qs, qg, qz = score(apply_curve(a, curve_lut(qy)), off_g, off_z)
        qcurve = " ".join(f"{x:g},{y:.5f}".rstrip("0").rstrip(".")
                          for x, y in zip(KNOTS_X, qy))
        print(f"[calib] quantile exposure {ex}: score {qs:.4f}  "
              f"median {qg['median']:.3f}  p10 {qg['pct'][10]:.3f} "
              f"(off {off_g['pct'][10]:.3f})", flush=True)
        lines.append(f"QUANTILE exposure={ex:.4f} score={qs:.4f} "
                     f"RENDER_CURVE={qcurve} achieved={json.dumps(qg)} "
                     f"zones={json.dumps(qz)}")
        if qbest is None or qs < qbest[0]:
            qbest = (qs, ex, qy, qcurve, qg, qz)

    qs, qe, qy, qcurve, qg, qz = qbest
    result_q = dict(method="quantile", score=qs, exposure=qe, curve=qcurve,
                    knots_x=KNOTS_X, knots_y=list(qy), achieved=qg, zones=qz)
    with open(os.path.join(OUT, "result_quantile.json"), "w") as f:
        json.dump(result_q, f, indent=2)
    lines += [
        f"QUANTILE BEST exposure={qe:.4f} score={qs:.4f}",
        f"RENDER_CURVE={qcurve}",
        f"achieved: {json.dumps(qg)}",
        f"zones   : {json.dumps(qz)}",
    ]
    with open(os.path.join(OUT, "fit.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()