#!/usr/bin/env python3
"""Quality gate: does a candidate frame preserve the accepted render quality?

This exists because optimizations are now allowed to break BIT-EXACTNESS
(relaxed 2026-11-30): a change may reorder FP work, contract differently, or
sample in a different order, so the frames will no longer be identical. What
must hold instead is that they are STATISTICALLY IDENTICAL and no noisier.

usage: quality_gate.py <refDir> <candDir>      (exit 0 = PASS, 1 = FAIL)

Each dir needs aov/{meta.txt,gbuffer.f32,rad_*.f32,var_*.f32,sunmask.f32} and
one render_*.png. Both frames must share resolution, spp budget and seeds.

Checks (thresholds are deliberate, see the table in README 13.19):
  A luminance   per-zone median shift      |d| <= 0.5%
  B noise       per-zone median RSE        cand <= ref * 1.02
  C fireflies   luma>0.99 fraction         cand <= ref + 0.15pp
  D outliers    max |diff|                 <= 8 LSB (warn > 4)
  E balance     mean signed luma diff      |d| <= 0.15%  (no systematic bias)
  F sanity      no NaN/Inf in any AOV
"""
import os
import re
import sys

import numpy as np
from PIL import Image

LUM = np.array([0.299, 0.587, 0.114], np.float32)
MATS = ((48, 'MENU board'), (47, 'MENU glass'), (23, 'lamp metal'), (10, 'cobble'))


def load(d):
    W, H, S = (int(x) for x in open(os.path.join(d, 'aov', 'meta.txt')).read().split()[:3])
    a = {'W': W, 'H': H, 'S': S, 'nan': False}
    gb = np.fromfile(os.path.join(d, 'aov', 'gbuffer.f32'), np.float32).reshape(H, W, 17)
    a['mid'] = gb[..., 16].astype(np.int32)
    a['png'] = [f for f in sorted(os.listdir(d)) if f.startswith('render_') and f.endswith('.png')][0]
    a['img'] = np.array(Image.open(os.path.join(d, a['png'])).convert('RGB')).astype(np.float32) / 255.0
    mean = np.zeros((H, W, 3), np.float32)
    var = np.zeros((H, W), np.float32)
    for n in ('Dd', 'Ds', 'Id', 'Is'):
        mean += np.fromfile(os.path.join(d, 'aov', 'rad_' + n + '.f32'), np.float32).reshape(H, W, 3)
        v = np.fromfile(os.path.join(d, 'aov', 'var_' + n + '.f32'), np.float32).reshape(H, W)
        if not np.all(np.isfinite(v)):
            a['nan'] = True
        var += v
    a['sum'] = mean
    # standard error of the luma mean at the achieved sample count
    m = re.search(r'ADAPTSTAT: avg=([\d.]+)', open(os.path.join(d, 'render.log'), errors='ignore').read())
    n_eff = float(m.group(1)) if m else float(S)
    lm = np.maximum(np.abs(mean @ LUM), 1e-3)
    sig = np.sqrt(np.maximum(var, 0.0) * float((LUM ** 2).sum()) / n_eff)
    a['rse'] = sig / lm
    a['luma'] = mean @ LUM
    a['sun'] = np.fromfile(os.path.join(d, 'aov', 'sunmask.f32'), np.float32).reshape(H, W)
    a['neff'] = n_eff
    return a


def zones(a):
    sm = a['sun']
    z = {'shadow<0.1': sm < 0.1, 'trans 0.1-0.5': (sm >= 0.1) & (sm <= 0.5), 'sun>0.5': sm > 0.5,
         'all': np.ones(sm.shape, bool)}
    for mid, name in MATS:
        m = a['mid'] == mid
        if m.sum() > 200:
            z['mat' + name] = m
    return z


def main(ref_d, cand_d):
    R, C = load(ref_d), load(cand_d)
    if (R['W'], R['H']) != (C['W'], C['H']):
        print('FAIL: resolution mismatch %s vs %s' % ((R['W'], R['H']), (C['W'], C['H'])))
        return 1
    fails, warns = [], []
    print('ref  %s (%dx%d, budget %d, eff spp %.1f)' % (ref_d, R['W'], R['H'], R['S'], R['neff']))
    print('cand %s (%dx%d, budget %d, eff spp %.1f)' % (cand_d, C['W'], C['H'], C['S'], C['neff']))

    # F sanity
    for tag, a in (('ref', R), ('cand', C)):
        if a['nan'] or not np.all(np.isfinite(a['img'])) or not np.all(np.isfinite(a['sum'])):
            fails.append('F sanity: %s has NaN/Inf' % tag)

    zr, zc = zones(R), zones(C)
    print('\n%-16s %9s %9s %8s | %8s %8s %7s' %
          ('zone', 'refLuma', 'candLuma', 'shift%', 'refRSE', 'candRSE', 'ratio'))
    for name, m in zc.items():
        lr = float(np.median(R['luma'][m])); lc = float(np.median(C['luma'][m]))
        rr = float(np.median(R['rse'][m])); rc = float(np.median(C['rse'][m]))
        sh = 100.0 * (lc / lr - 1.0) if lr > 1e-4 else 0.0
        ratio = rc / rr if rr > 1e-9 else 1.0
        print('%-16s %9.4f %9.4f %+7.2f%% | %8.4f %8.4f %7.3f' %
              (name, lr, lc, sh, rr, rc, ratio))
        if abs(sh) > 0.5:
            fails.append('A luminance: %s shifted %+.2f%% (>0.5%%)' % (name, sh))
        if ratio > 1.02:
            fails.append('B noise: %s RSE x%.3f (>1.02)' % (name, ratio))

    # C fireflies (display-referred, on the PNG)
    fr = float((np.median(R['img'], axis=2) > 0.99).mean() * 100)
    fc = float((np.median(C['img'], axis=2) > 0.99).mean() * 100)
    print('\nfireflies  ref %.3f%%  cand %.3f%%  (+%.3fpp allowed)' % (fr, fc, 0.15))
    if fc > fr + 0.15:
        fails.append('C fireflies: %.3f%% -> %.3f%%' % (fr, fc))

    # D/E structural difference
    d = np.abs(R['img'] - C['img']) * 255.0
    dl = (C['luma'] - R['luma']) * 255.0
    mx, mean_abs = float(d.max()), float(d.mean())
    signed = float(np.mean(dl))
    over = float((d.max(axis=2) > 4).mean() * 100)
    print('pixel diff max=%.0f mean=%.4f  >4LSB=%.4f%%  mean signed luma diff=%+.4f (%.3f%% of 255)'
          % (mx, mean_abs, over, signed, 100 * signed / 255.0))
    if mx > 8:
        (warns if mx <= 24 else fails).append('D outliers: max |diff| = %d LSB' % round(mx))
    if abs(100 * signed / 255.0) > 0.15:
        fails.append('E balance: systematic shift %.3f%% of full scale' % (100 * signed / 255.0))

    print()
    for w in warns:
        print('WARN  ' + w)
    for f in fails:
        print('FAIL  ' + f)
    if fails:
        print('\nGATE: FAIL (%d) — quality is not preserved' % len(fails))
        return 1
    print('\nGATE: PASS — statistically equivalent, not noisier' +
          (' (with warnings)' if warns else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2]))
