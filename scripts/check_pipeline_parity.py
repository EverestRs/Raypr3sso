#!/usr/bin/env python3
"""Bit/statistics parity check between the megakernel and wavefront frames.

Usage: check_pipeline_parity.py <mega_dir> <wave_dir>

Same build + same seed sequence => the two paths should be (near) identical.
Reports: PNG max/fraction diff, AOV per-buffer max diff, materialID channel
presence, MENU(id48) luma, lamp(id23) colour.
"""
import sys, os
import numpy as np
from PIL import Image


def find_png(d):
    for f in sorted(os.listdir(d)):
        if f.startswith('render_') and f.endswith('.png'):
            return os.path.join(d, f)
    raise SystemExit('no render PNG in ' + d)


def lum(a):
    return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]


def main(m, w):
    pa, pb = find_png(m), find_png(w)
    A = np.array(Image.open(pa).convert('RGB'))
    B = np.array(Image.open(pb).convert('RGB'))
    print('PNG  mega=%s\n     wf  =%s' % (os.path.basename(pa), os.path.basename(pb)))
    if A.shape != B.shape:
        raise SystemExit('shape mismatch %s vs %s' % (A.shape, B.shape))
    d = np.abs(A.astype(np.int16) - B.astype(np.int16))
    print('  exact-equal : %s' % np.array_equal(A, B))
    print('  max |diff|  : %d / 255' % d.max())
    print('  mean |diff| : %.4f' % d.mean())
    print('  differing px: %.4f%%' % (100.0 * (d.max(axis=2) > 0).mean()))
    print('  px with >2  : %.4f%%' % (100.0 * (d.max(axis=2) > 2).mean()))

    meta = open(os.path.join(m, 'aov', 'meta.txt')).read().split()
    W, H = int(meta[0]), int(meta[1])
    for name, chan in (('gbuffer', 17), ('rad_Dd', 3), ('rad_Ds', 3),
                       ('rad_Id', 3), ('rad_Is', 3), ('sunmask', 1)):
        fa = os.path.join(m, 'aov', name + '.f32')
        fb = os.path.join(w, 'aov', name + '.f32')
        if not (os.path.exists(fa) and os.path.exists(fb)):
            print('  %-9s SKIP (missing)' % name)
            continue
        X = np.fromfile(fa, np.float32).reshape(H, W, chan)
        Y = np.fromfile(fb, np.float32).reshape(H, W, chan)
        dd = np.abs(X - Y)
        rel = dd.max() / max(1e-9, np.abs(X).max())
        print('  %-9s max=%.6g rel=%.3e  mean=%.3g' % (name, dd.max(), rel, dd.mean()))

    ga = np.fromfile(os.path.join(m, 'aov', 'gbuffer.f32'), np.float32).reshape(H, W, 17)
    gb = np.fromfile(os.path.join(w, 'aov', 'gbuffer.f32'), np.float32).reshape(H, W, 17)
    ma, mb = ga[..., 16].astype(int), gb[..., 16].astype(int)
    print('materialID  mega nonzero=%.2f%%  wf nonzero=%.2f%%  agree=%.4f%%'
          % (100 * (ma != 0).mean(), 100 * (mb != 0).mean(), 100 * (ma == mb).mean()))
    print('            mega distinct=%d  wf distinct=%d' % (len(np.unique(ma)), len(np.unique(mb))))

    pngA = A.astype(np.float32) / 255.0
    pngB = B.astype(np.float32) / 255.0
    for tag, mid, img in (('mega', ma, pngA), ('wf', mb, pngB)):
        for midv, label in ((48, 'MENU id48'), (23, 'lamp id23'), (10, 'cobble id10')):
            msk = mid == midv
            if msk.sum() == 0:
                print('  %-10s %-10s n=0' % (tag, label))
                continue
            c = img[msk]
            print('  %-10s %-10s n=%-7d luma=%.4f  R/B=%.3f R/G=%.3f'
                  % (tag, label, msk.sum(), np.median(lum(c)),
                     np.median(c[..., 0] / np.maximum(c[..., 2], 1e-6)),
                     np.median(c[..., 0] / np.maximum(c[..., 1], 1e-6))))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
