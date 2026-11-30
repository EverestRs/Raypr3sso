#!/usr/bin/env python3
"""Adaptive-SPP A/B quality/speed report.

Usage: adaptive_ab.py <refDir> <candDir>

refDir  = the accepted-quality frame (current adaptive config, or fixed SPP)
candDir = the candidate (relaxed thresh/min)

Reports: ADAPTSTAT + wall clock from render.log, predicted per-pixel MC noise
(RSE from the var_* AOVs) split by sunmask zone, and the image-space difference
between the two frames.
"""
import sys, os, re
import numpy as np
from PIL import Image

LUM = np.array([0.299, 0.587, 0.114], np.float32)


def meta(d):
    w, h, s = open(os.path.join(d, 'aov', 'meta.txt')).read().split()[:3]
    return int(w), int(h), int(s)


def stats(d):
    txt = open(os.path.join(d, 'render.log'), errors='ignore').read()
    ad = re.search(r'ADAPTSTAT: avg=([\d.]+) min=(\d+) max=(\d+) budget=(\d+) '
                   r'earlyStop=(\d+)/(\d+) \(([\d.]+)%\)', txt)
    wall = re.search(r'wall=(\d+)s', txt)
    render_s = re.findall(r'renderGPU (?:Wavefront )?(?:done|elapsed)[^\n]*', txt)
    return dict(adapt=ad.groups() if ad else None, wall=wall.group(1) if wall else '?',
                tail=render_s[-1] if render_s else '')


def png(d):
    for f in sorted(os.listdir(d)):
        if f.startswith('render_') and f.endswith('.png'):
            return np.array(Image.open(os.path.join(d, f)).convert('RGB')).astype(np.float32) / 255.0
    raise SystemExit('no png in ' + d)


def noise(d):
    """Predicted RSE of the luma mean at the achieved sample count."""
    W, H, S = meta(d)
    txt = open(os.path.join(d, 'render.log'), errors='ignore').read()
    m = re.search(r'ADAPTSTAT: avg=([\d.]+)', txt)
    n = float(m.group(1)) if m else float(S)
    mean = np.zeros((H, W, 3), np.float32)
    var = np.zeros((H, W), np.float32)
    for nm in ('Dd', 'Ds', 'Id', 'Is'):
        r = np.fromfile(os.path.join(d, 'aov', 'rad_' + nm + '.f32'), np.float32).reshape(H, W, 3)
        v = np.fromfile(os.path.join(d, 'aov', 'var_' + nm + '.f32'), np.float32).reshape(H, W)
        mean += r
        var += v
    lm = np.maximum(np.abs(mean @ LUM), 1e-3)
    # var_* is the per-sample variance (sample var of the AOV), so the standard
    # error of the MEAN is sqrt(var / n) — the same /n the in-kernel test uses.
    sig = np.sqrt(np.maximum(var, 0) * float((LUM ** 2).sum()) / n)
    rse = sig / lm
    sm = np.fromfile(os.path.join(d, 'aov', 'sunmask.f32'), np.float32).reshape(H, W)
    return rse, lm, sm


def main(ref, cand):
    for tag, d in (('REF ', ref), ('CAND', cand)):
        st = stats(d)
        print('%s %s' % (tag, d))
        print('   ADAPTSTAT: %s   wall=%ss' % (
            'avg=%s min=%s max=%s budget=%s earlyStop=%s/%s (%s%%)' % st['adapt'] if st['adapt']
            else 'adaptive OFF (fixed spp)', st['wall']))
        print('   %s' % st['tail'])

    W, H, _ = meta(ref)
    assert meta(cand)[:2] == (W, H), 'resolution mismatch'
    A, B = png(ref), png(cand)
    da = np.abs(A - B) * 255.0
    la = A @ LUM; lb = B @ LUM
    print('\nimage diff REF vs CAND:')
    print('   max=%.0f  mean=%.3f  RMSE=%.3f (8-bit levels)' % (
        da.max(), da.mean(), np.sqrt(((la - lb) ** 2).mean()) * 255))
    for t in (1, 2, 4, 8):
        print('   px with luma diff >%-2d: %6.3f%%' % (t, 100 * (np.abs(la - lb) * 255 > t).mean()))

    ra, lma, sm_a = noise(ref)
    rb, lmb, sm_b = noise(cand)
    print('\npredicted MC noise (RSE of luma), by sunmask zone:')
    zones = [('sun>0.5', sm_a > 0.5), ('trans 0.1-0.5', (sm_a >= 0.1) & (sm_a <= 0.5)),
             ('shadow<0.1', sm_a < 0.1), ('all', np.ones_like(sm_a, bool))]
    print('   %-16s %-8s %-8s %-8s %-8s' % ('zone', 'refRSE', 'candRSE', 'ratio', 'n'))
    for name, m in zones:
        a = np.median(ra[m]); b = np.median(rb[m])
        print('   %-16s %-8.4f %-8.4f %-8.2f %-8d' % (name, a, b, b / max(a, 1e-6), m.sum()))
    # brightness must not move
    for name, m in zones:
        a = np.median(lma[m]); b = np.median(lmb[m])
        if a > 0.01:
            print('   luma shift %-16s ref=%.4f cand=%.4f  %+.2f%%' % (name, a, b, 100 * (b / a - 1)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
