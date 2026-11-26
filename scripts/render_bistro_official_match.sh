#!/bin/bash
# Day exterior calibration baseline (pre-UV-fix rig; README 13.6/13.13).
# Camera is the offline PnP resection of the official plate
# (scripts/pnp_camera.py -> output_pnp/pose.json: 46/56 inliers, 0.47px
# median, world-up/no-roll). The v11 delivery and its band LUT are archived
# under output_gpu/archive_pre_uvfix / scripts/attic/pre_uvfix; the LUT was
# fitted on mirrored FBX UVs and is deliberately not applied here.
# Exposure 0.6535 and RENDER_CURVE are the 2026-11-25 zone calibration on
# this baseline (480p sweep; real check median 0.345 vs official 0.349,
# zone MAE 0.049; the facade/Vespa residual is albedo/lighting, not luma).
#
# The calibrated sun/sky/ACES/split-tone/curve/OIDN/adaptive rig ships IN the
# `daylight` preset (scene_presets.h) — no env setup needed. `preset daylight
# rig` installs it as process defaults; any RENDER_* env exported before launch
# still overrides per knob.
#
# Usage: ./scripts/render_bistro_official_match.sh [budget_spp] [wavefront]
cd "$(dirname "$0")/.."
SPP=${1:-2048}
WF=${2:-0}
OUT=output_gpu/official_match_uvfix
mkdir -p $OUT

# Never inherit a pre-UV LUT from the caller's shell or a prior session.
unset RENDER_GRADE_BANDS

if [ "$WF" = "1" ]; then
  export RENDER_WAVEFRONT=1
  export RENDER_WF_SORT=1
  export RENDER_WF_MATBATCH=1
fi

{
  echo "preset daylight rig"     # installs rig env (args 'rig' itself unused)
  echo "create model bext models/Bistro_v5_2 BistroExterior.fbx models/Bistro_v5_2/qwantani_azm55_4k.hdr"
  echo "create args final"
  echo "1920"           # width  (official image is 1920x1061)
  echo "1061"           # height
  echo "$SPP"           # adaptive budget (preset default 2048)
  echo "12"             # max depth
  echo "0.6535"         # exposure (2026-11-25 zone calibration)
  echo "-23.011794 6.429860 -0.190645"  # camera position (PnP)
  echo "0.965115 -0.260518 0.026140"     # camera direction
  echo "37.8505"                         # fov (vertical, PnP)
  echo "$OUT"
  echo "render bext final gpu"
  echo "exit"
} | ./build/Raypr3sso 2>&1 | tee $OUT/render_log.txt | grep -E "Rig installed|ADAPTSTAT|AOVSTAT|SUNMASK|OIDN|AO:|DENOISE done|Done in|Output file|CUDA ERROR|NOTE:"

echo "=== done ==="
ls -la $OUT/*.png
