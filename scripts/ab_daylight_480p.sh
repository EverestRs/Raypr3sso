#!/bin/bash
# Controlled daylight A/B — 480p, one camera, one GPU scene, post stages
# added one at a time, on the FBX-V-flipped UV path. Texture filtering
# (mips + 4x aniso) is ON in every stage.
#
#   s0_raw               ACES + exposure 0.70 only
#                        (no denoise/AO/bloom/WB/SAT/split/curve/LUT)
#   s1_oidn              + OIDN (albedo+normal guides), detail transfer off
#   s2_oidn_detail       + albedo detail transfer (2.0, 3 scales, decay .7)
#
# The pre-UV v11 band LUT is intentionally absent: it was fitted on mirrored
# UVs and is archived under scripts/attic/pre_uvfix. Re-fit with
# scripts/make_lut_grade.py only after this A/B, if still needed.
#
# 320 spp = the denoiser's SPP_REF: at >= 320 the energy-gain compensation is
# a no-op, so the OIDN stages differ from raw only by the filters themselves.
cd "$(dirname "$0")/.."
ROOT=output_ab/daylight_480p_uvfix
mkdir -p "$ROOT"

# ---- Lighting rig (pre-UV v11 baseline; LUT removed) ----
export RENDER_SKY_SCALE=2.3 RENDER_SKY_TINT="0.80 0.92 1.22"
export RENDER_SKY_HORIZON=0.5 RENDER_SKY_HTRANS=0.6
export RENDER_SKY_FOCUS_DIM=0.999 RENDER_SKY_FOCUS_CONE=12
export RENDER_EMISSION_SCALE=0.008
export RENDER_SUN_AZ=-50 RENDER_SUN_EL=55 RENDER_SUN_INT=14
export RENDER_SUN_TINT="1.03 0.85 0.70"
export RENDER_INDIRECT_SCALE=0.48

# ---- The fix under test: texture filtering on the daylight path ----
export RENDER_MIPMAP=1 RENDER_ANISO=4

# ---- Neutral post baseline ----
export RENDER_TONEMAP=aces
export RENDER_BLOOM=0
export RENDER_AO=0
export RENDER_WB_STRENGTH=0
export RENDER_SATURATION=1.0
export RENDER_SPLIT_KEY=luma RENDER_SPLIT_WARM=0 RENDER_SPLIT_COOL=0
unset RENDER_CURVE RENDER_GRADE_BANDS
export RENDER_DENOISE=0

args_block() {  # $1 = args id, $2 = output dir
    echo "create args $1"
    echo "480"; echo "265"          # 480p at the v11 aspect (1920x1061)
    echo "320"                      # fixed spp (no adaptive confound)
    echo "12"; echo "0.70"
    # Official camera from the offline PnP resection (output_pnp/pose.json).
    echo "-23.011794 6.429860 -0.190645"
    echo "0.965115 -0.260518 0.026140"
    echo "37.8505"
    echo "$2"
}

{
    echo "create model bext models/Bistro_v5_2 BistroExterior.fbx models/Bistro_v5_2/qwantani_azm55_4k.hdr"
    args_block a0 "$ROOT/s0_raw"
    args_block a1 "$ROOT/s1_oidn"
    args_block a2 "$ROOT/s2_oidn_detail"

    echo "render bext a0 gpu"

    echo "setenv RENDER_DENOISE 1"
    echo "setenv RENDER_OIDN 1"
    echo "setenv RENDER_DENOISE_DETAIL 0"
    echo "render bext a1 gpu"

    echo "setenv RENDER_DENOISE_DETAIL 2.0"
    echo "setenv RENDER_DENOISE_DETAIL_SCALES 3"
    echo "setenv RENDER_DENOISE_DETAIL_DECAY 0.7"
    echo "render bext a2 gpu"
    echo "exit"
} | ./build/Raypr3sso 2>&1 | tee "$ROOT/render_log.txt" \
  | grep -E "Render args|env |OIDN|AO:|DENOISE done|WB:|Contrast curve|Done in|Output file|CUDA ERROR"

# Contact sheet + per-stage metrics (PIL only; numpy is not a dependency).
python3 - "$ROOT" <<'PY'
import glob, os, sys
from PIL import Image, ImageDraw, ImageStat

root = sys.argv[1]
stages = [
    ("s0_raw", "s0 raw (ACES+exp)"),
    ("s1_oidn", "s1 +OIDN"),
    ("s2_oidn_detail", "s2 +detail"),
]
imgs, rows = [], []
for d, label in stages:
    files = sorted(glob.glob(os.path.join(root, d, "render_*.png")))
    if not files:
        print(f"MISSING {d}")
        continue
    im = Image.open(files[-1]).convert("RGB")
    imgs.append((label, im))
    g = im.convert("L")
    px = list(g.getdata())
    w, h = im.size
    lap = 0
    for y in range(1, h - 1):
        base = y * w
        for x in range(1, w - 1):
            i = base + x
            lap += abs(4 * px[i] - px[i-1] - px[i+1] - px[i-w] - px[i+w])
    st = ImageStat.Stat(im)
    mean = [c / 255.0 for c in st.mean]
    chroma = sum(max(p) - min(p) for p in im.getdata()) / (255.0 * w * h)
    rows.append((label, mean, chroma, lap / float((w-2)*(h-2))))

print("\nstage                 mean R/G/B            chroma   HF(mean|lap|)")
for label, mean, chroma, hf in rows:
    print(f"{label:<20} {mean[0]:.3f}/{mean[1]:.3f}/{mean[2]:.3f}   {chroma:.4f}   {hf:.2f}")

if imgs:
    w, h = imgs[0][1].size
    bar = 22
    sheet = Image.new("RGB", (w * 2, (h + bar) * 2), (20, 20, 20))
    dr = ImageDraw.Draw(sheet)
    for k, (label, im) in enumerate(imgs):
        x, y = (k % 2) * w, (k // 2) * (h + bar)
        dr.text((x + 6, y + 4), label, fill=(235, 235, 235))
        sheet.paste(im, (x, y + bar))
    out = os.path.join(root, "ab_contact_sheet.png")
    sheet.save(out)
    print(f"\ncontact sheet: {out}")
PY