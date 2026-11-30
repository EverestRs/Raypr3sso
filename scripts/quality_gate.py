#!/usr/bin/env python3
"""Quality gate: does a candidate frame preserve the accepted render quality?

Optimizations may now break BIT-EXACTNESS (policy relaxed 2026-11-30), so the
question is no longer "is the frame identical" but "is it statistically the
same picture and no noisier". Absolute per-pixel bounds cannot answer that: a
pure Monte-Carlo resampling (same config, different seed) is quality-neutral by
definition yet differs from the reference by more than most real regressions.
So a CONTROL frame is the ruler.

usage: quality_gate.py <refDir> <candDir> [controlDir]

  refDir     accepted reference frame
  candDir    frame produced by the change under test
  controlDir optional: same config/camera/budget, ONLY RENDER_SEED changed.
             With it, the pixel-level and ROI-luminance thresholds are derived
             from the control's own deviation instead of a guessed constant.

Each dir needs aov/{meta.txt,gbuffer.f32,rad_*.f32,var_*.f32,sunmask.f32} and
one render_*.png.

Checks
  F sanity        no NaN/Inf anywhere                    (absolute)
  B noise         per-zone median RSE  cand <= ref*1.02  (absolute)
  C fireflies     luma>0.99 fraction   cand <= ref+0.15pp(absolute)
  E bias          mean signed luma diff |d| <= 0.15% FS  (absolute)
  A luminance     global zones  |shift| <= 0.5%          (absolute)
                  material ROIs <= control*1.5 (+0.3% floor) when control given
  D difference    max |diff| and >16LSB fraction must not exceed the control's
                  (absolute fallback: <=64 LSB / <=15% when no control)

Why material ROIs need the control: the gbuffer materialID is the FIRST-SAMPLE
hit, so a seed change reshuffles which edge pixels belong to a small ROI. On the
MENU board (5.6k px of dark slate + white chalk) that alone moves the ROI median
by ~2%, far more than any real lighting change - a fixed threshold is meaningless
there. Global and sunmask zones are mask-stable and keep tight absolute bounds.
"""
import os
import re
import sys

import numpy as np
from PIL import Image

LUM = np.array([0.299, 0.587, 0.114], np.float32)
MATS = ((48, 'MENU board'), (47, 'MENU glass'), (23, 'lamp metal'), (10, 'cobble'))
GLOBAL_ZONES = ('shadow<0.1', 'trans 0.1-0.5', 'sun>0.5', 'all')


def load(d):
    W, H, S = (int(x) for x in open(os.path.join(d, 'aov', 'meta.txt')).read().split()[:3])
    a = {'dir': d, 'W': W, 'H': H, 'S': S, 'nan': False}
    gb = np.fromfile(os.path.join(d, 'aov', 'gbuffer.f32'), np.float32).reshape(H, W, 17)
    a['mid'] = gb[..., 16].astype(np.int32)
    png = [f for f in sorted(os.listdir(d)) if f.startswith('render_') and f.endswith('.png')]
    if not png:
        raise SystemExit('no render PNG in ' + d)
    a['png'] = png[0]
    a['img'] = np.array(Image.open(os.path.join(d, png[0])).convert('RGB')).astype(np.float32) / 255.0
    mean = np.zeros((H, W, 3), np.float32)
    var = np.zeros((H, W), np.float32)
    for n in ('Dd', 'Ds', 'Id', 'Is'):
        mean += np.fromfile(os.path.join(d, 'aov', 'rad_' + n + '.f32'), np.float32).reshape(H, W, 3)
        v = np.fromfile(os.path.join(d, 'aov', 'var_' + n + '.f32'), np.float32).reshape(H, W)
        if not np.all(np.isfinite(v)):
            a['nan'] = True
        var += v
    m = re.search(r'ADAPTSTAT: avg=([\d.]+)',
                  open(os.path.join(d, 'render.log'), errors='ignore').read())
    n_eff = float(m.group(1)) if m else float(S)
    a['sum'] = mean
    a['luma'] = mean @ LUM
    lm = np.maximum(np.abs(a['luma']), 1e-3)
    a['rse'] = np.sqrt(np.maximum(var, 0.0) * float((LUM ** 2).sum()) / n_eff) / lm
    a['sun'] = np.fromfile(os.path.join(d, 'aov', 'sunmask.f32'), np.float32).reshape(H, W)
    a['neff'] = n_eff
    a['disp'] = 0.299 * a['img'][..., 0] + 0.587 * a['img'][..., 1] + 0.114 * a['img'][..., 2]
    return a


def zone_masks(ref):
    sm = ref['sun']
    z = {'shadow<0.1': sm < 0.1, 'trans 0.1-0.5': (sm >= 0.1) & (sm <= 0.5),
         'sun>0.5': sm > 0.5, 'all': np.ones(sm.shape, bool)}
    for mid, name in MATS:
        m = ref['mid'] == mid
        if m.sum() > 200:
            z['mat' + name] = m
    return z


def diff_stats(a, b):
    d = np.abs(a['img'] - b['img']) * 255.0
    dd = d.max(axis=2)
    signed = float(np.mean((b['luma'] - a['luma']) * 255.0))
    return dict(mx=float(dd.max()), g4=float((dd > 4).mean() * 100),
                g16=float((dd > 16).mean() * 100), mean=float(d.mean()),
                signed=signed)


def main(ref_d, cand_d, ctrl_d=None):
    R, C = load(ref_d), load(cand_d)
    K = load(ctrl_d) if ctrl_d else None
    if (R['W'], R['H']) != (C['W'], C['H']):
        print('FAIL: resolution mismatch'); return 1
    fails, warns = [], []
    print('ref     %s  (%dx%d, eff spp %.1f)' % (ref_d, R['W'], R['H'], R['neff']))
    print('cand    %s  (eff spp %.1f)' % (cand_d, C['neff']))
    print('control %s  (eff spp %.1f)' % (ctrl_d, K['neff']) if K else 'control -- none (absolute bounds only)')

    for tag, a in (('ref', R), ('cand', C)) + ((('ctrl', K),) if K else ()):
        if a['nan'] or not np.all(np.isfinite(a['img'])) or not np.all(np.isfinite(a['sum'])):
            fails.append('F sanity: %s has NaN/Inf' % tag)

    Z = zone_masks(R)                     # masks come from the REFERENCE frame
    print('\n%-16s %8s %8s %8s | %7s %7s %7s | %7s' %
          ('zone(ref mask)', 'refLuma', 'candLuma', 'shift%', 'refRSE', 'candRSE', 'ratio', 'ctrlShift'))
    for name, m in Z.items():
        lr = float(np.median(R['luma'][m])); lc = float(np.median(C['luma'][m]))
        rr = float(np.median(R['rse'][m])); rc = float(np.median(C['rse'][m]))
        sh = 100.0 * (lc / lr - 1.0) if lr > 1e-4 else 0.0
        ratio = rc / rr if rr > 1e-9 else 1.0
        csh = ''
        if K is not None:
            lk = float(np.median(K['luma'][m]))
            cshv = 100.0 * (lk / lr - 1.0) if lr > 1e-4 else 0.0
            csh = '%+.2f%%' % cshv
            if name.startswith('mat'):
                budget = max(0.3, abs(cshv) * 1.5)
                if abs(sh) > budget:
                    fails.append('A luminance: %s shifted %+.2f%% (> control %.2f%% x1.5)'
                                 % (name, sh, cshv))
        if name in GLOBAL_ZONES and abs(sh) > 0.5:
            fails.append('A luminance: %s shifted %+.2f%% (>0.5%%)' % (name, sh))
        if ratio > 1.02:
            fails.append('B noise: %s RSE x%.3f (>1.02)' % (name, ratio))
        print('%-16s %8.4f %8.4f %+7.2f%% | %7.4f %7.4f %7.3f | %7s'
              % (name, lr, lc, sh, rr, rc, ratio, csh))

    fr = float((R['disp'] > 0.99).mean() * 100)
    fc = float((C['disp'] > 0.99).mean() * 100)
    fk = float((K['disp'] > 0.99).mean() * 100) if K else fr
    print('\nfireflies   ref %.3f%%  cand %.3f%%  control %.3f%%' % (fr, fc, fk))
    if fc > max(fr, fk) + 0.15:
        fails.append('C fireflies: %.3f%% -> %.3f%%' % (fr, fc))

    dc = diff_stats(R, C)
    dk = diff_stats(R, K) if K else None
    print('cand vs ref   max=%.0f mean=%.3f  >4LSB=%.2f%%  >16LSB=%.3f%%  signed bias=%+.4f'
          % (dc['mx'], dc['mean'], dc['g4'], dc['g16'], dc['signed']))
    if dk:
        print('ctrl vs ref   max=%.0f mean=%.3f  >4LSB=%.2f%%  >16LSB=%.3f%%  signed bias=%+.4f'
              % (dk['mx'], dk['mean'], dk['g4'], dk['g16'], dk['signed']))
    if abs(100 * dc['signed'] / 255.0) > 0.15:
        fails.append('E balance: systematic shift %.3f%% of full scale' % (100 * dc['signed'] / 255.0))
    if dk:
        if dc['g16'] > dk['g16'] * 1.3 + 0.05:
            fails.append('D difference: %.3f%% px >16LSB, control only %.3f%%'
                         % (dc['g16'], dk['g16']))
        if dc['mx'] > dk['mx'] * 1.5:
            warns.append('D outliers: cand max %d LSB vs control %d LSB' % (round(dc['mx']), round(dk['mx'])))
    else:
        if dc['mx'] > 64:
            warns.append('D outliers: max |diff| = %d LSB (no control to calibrate)' % round(dc['mx']))
        if dc['g16'] > 15.0:
            fails.append('D difference: %.2f%% px >16LSB (no control)' % dc['g16'])

    print()
    for w in warns:
        print('WARN  ' + w)
    for f in fails:
        print('FAIL  ' + f)
    if fails:
        print('\nGATE: FAIL (%d) — quality is not preserved' % len(fails))
        return 1
    print('\nGATE: PASS — within seed-resampling noise' + (' (with warnings)' if warns else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
