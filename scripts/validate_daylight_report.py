#!/usr/bin/env python3
"""Resolution-aware acceptance report for the daylight rig, from an AOV dump.

Runs at any dumped size; global exposure is always compared against the official
plate at its NATIVE resolution, per-material ROIs use the BOX-rescaled plate so
masks line up. Companion to scripts/check_daylight_baseline.py (which holds the
absolute thresholds); this one prints the per-zone table and side-by-sides.

Usage: validate_daylight_report.py <render_dir> [out_dir]
Writes markdown + side-by-side images under out_dir (default: same dir).
"""
import sys, os, json
import numpy as np
from PIL import Image

OFFICIAL = 'reference/official_bistro_exterior1_daylight.png'

def lum(a): return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]

def main(d, out):
    os.makedirs(out, exist_ok=True)
    meta = open(os.path.join(d, 'aov', 'meta.txt')).read().split()
    W, H = int(meta[0]), int(meta[1])
    gb = np.fromfile(os.path.join(d, 'aov', 'gbuffer.f32'), dtype=np.float32).reshape(H, W, 17)
    mid = gb[..., 16].astype(int)
    png = [f for f in os.listdir(d) if f.startswith('render_') and f.endswith('.png')][0]
    # spp read back from the render log's denoise line (adaptive may stop early)
    spp = '?'
    try:
        for ln in open(os.path.join(d, 'render.log'), errors='ignore'):
            if 'DENOISE done' in ln and 'spp=' in ln:
                spp = ln.split('spp=')[1].split()[0]
    except Exception:
        pass
    our = np.array(Image.open(os.path.join(d, png)).convert('RGB')).astype(np.float32) / 255.0
    off = np.array(Image.open(OFFICIAL).convert('RGB').resize((W, H), Image.BOX)).astype(np.float32) / 255.0
    # Global exposure is compared against the official plate at its NATIVE
    # resolution: any downscale inflates the official median (BOX +3.8%,
    # LANCZOS +3.1% at 480) because the plate's fine detail is high-contrast.
    # Per-material ROIs still use the BOX-resized plate so masks line up.
    off_nat = np.array(Image.open(OFFICIAL).convert('RGB')).astype(np.float32) / 255.0

    def gstats(a):
        l = lum(a)
        return dict(med=float(np.median(l)), mean=float(l.mean()),
                    p25=float(np.percentile(l, 25)),
                    p75=float(np.percentile(l, 75)),
                    rb=float(np.median(a[..., 0] / np.maximum(a[..., 2], 1e-6))))

    def mstats(a, m):
        mk = mid == m
        if mk.sum() == 0: return None
        c = a[mk]; l = lum(c)
        return dict(n=int(mk.sum()), med=float(np.median(l)),
                    rb=float(np.median(c[..., 0] / np.maximum(c[..., 2], 1e-6))),
                    p10=float(np.percentile(l, 10)), p50=float(np.median(l)),
                    p90=float(np.percentile(l, 90)))

    res = {}
    for tag, a in (('official', off), ('ours', our)):
        res[tag] = dict(global_=gstats(a),
                        menu=mstats(a, 48), glass=mstats(a, 47),
                        lamp=mstats(a, 23), cobble=mstats(a, 10))

    rows = []
    def cmp(name, key, pct):
        o = res['official'][key]; u = res['ours'][key]
        if o is None or u is None: return
        err = (u['med'] - o['med']) / max(o['med'], 1e-6) * 100
        ok = abs(err) <= pct
        rows.append((name, o['med'], u['med'], err, pct, ok))

    ng = gstats(off_nat)
    gm_u = res['ours']['global_']
    for nm, k in (('global median', 'med'), ('global mean', 'mean')):
        e = (gm_u[k] - ng[k]) / max(ng[k], 1e-6) * 100
        rows.append((nm, ng[k], gm_u[k], e, 5.0, abs(e) <= 5.0))
    cmp('MENU board(id48)', 'menu', 10.0)
    cmp('Menu glass(id47)', 'glass', 30.0)
    cmp('Lamp metal(id23)', 'lamp', 15.0)
    cmp('Cobblestone(id10)', 'cobble', 15.0)

    # side-by-side full frame and MENU crop
    sbs = np.concatenate([off, our], axis=1)
    im = Image.fromarray((sbs * 255).astype(np.uint8))
    im.save(os.path.join(out, 'sbs_full_480.png'))
    ys, xs = np.where(mid == 48)
    if len(xs):
        x0, x1 = max(0, xs.min() - 6), min(W, xs.max() + 6)
        y0, y1 = max(0, ys.min() - 6), min(H, ys.max() + 6)
        crop = np.concatenate([off[y0:y1, x0:x1], our[y0:y1, x0:x1]], axis=1)
        ci = Image.fromarray((crop * 255).astype(np.uint8))
        ci = ci.resize((ci.width * 5, ci.height * 5), Image.NEAREST)
        ci.save(os.path.join(out, 'sbs_menu_480.png'))

    lines = ['# 低分辨率验收', '',
             f'- 渲染：`{d}`', f'- 分辨率：{W}x{H} @ {spp} spp',
             '- 全局指标对官方**原生 1920** 统计（下采样会把官方中位抬高 3~4%）；分区指标按 BOX 缩放对位',
             '', '| 指标 | 官方 | 我们 | 偏差 | 容差 | 结果 |', '|---|---:|---:|---:|---:|:--:|']
    allok = True
    for name, o, u, err, pct, _ in rows:
        ok = abs(err) <= pct
        allok &= ok
        lines.append(f'| {name} | {o:.3f} | {u:.3f} | {err:+.1f}% | ±{pct:.0f}% | {"PASS" if ok else "FAIL"} |')
    og = res['official']['global_']; ug = res['ours']['global_']
    lines += ['', f"- 全局 P25/P75：官方 {og['p25']:.3f}/{og['p75']:.3f}，我们 {ug['p25']:.3f}/{ug['p75']:.3f}",
              f"- 全局中位 R/B：官方 {og['rb']:.3f}，我们 {ug['rb']:.3f}"]
    if res['ours']['lamp']:
        ol, ul = res['official']['lamp'], res['ours']['lamp']
        lines.append(f"- 灯杆分位 L：官方 p10/p50/p90 {ol['p10']:.3f}/{ol['p50']:.3f}/{ol['p90']:.3f}，"
                     f"我们 {ul['p10']:.3f}/{ul['p50']:.3f}/{ul['p90']:.3f}")
    lines += ['', f"**总体：{'PASS' if allok else 'FAIL'}**"]
    tag = f'validate_{W}x{H}'
    open(os.path.join(out, tag + '.md'), 'w').write('\n'.join(lines) + '\n')
    json.dump(res, open(os.path.join(out, tag + '.json'), 'w'), indent=1)
    print('\n'.join(lines))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else sys.argv[1])