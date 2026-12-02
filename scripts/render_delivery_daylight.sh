#!/bin/bash
# 1920x1061 daylight delivery frame (the frame README 13.16/13.19/13.20 was
# accepted on; current config = delivery_wf_k2, ~1928s on an idle V100).
# Wavefront path (RENDER_WAVEFRONT=1) + adaptive SPP (thresh 0.02 / min 48 /
# budget 2048) + AOV dump so scripts/validate_daylight_report.py and
# scripts/check_daylight_baseline.py can run on it. NEE K=2 comes from the
# daylight preset rig (kDaylightRig), not from an env override here.
#   usage: scripts/render_delivery_daylight.sh [out_dir]   (default output_gpu/delivery_wf)
set -u
cd "$(dirname "$0")/.." || exit 1
dir=${1:-output_gpu/delivery_wf}
mkdir -p "$dir"
t0=$(date +%s)
env -u LD_LIBRARY_PATH RENDER_DUMPAOV=1 RENDER_WAVEFRONT=1 ./build/Raypr3sso <<EOF > "$dir/render.log" 2>&1
preset daylight rig
create model bext models/Bistro_v5_2 BistroExterior.fbx models/Bistro_v5_2/qwantani_azm55_4k.hdr
create args final
1920
1061
2048
12
0.65
-23.011794 6.429860 -0.190645
0.965115 -0.260518 0.026140
37.8505
$dir
render bext final gpu
exit
EOF
rc=$?
echo "delivery_wf exit=$rc wall=$(( $(date +%s) - t0 ))s" >> "$dir/render.log"
echo "delivery_wf exit=$rc wall=$(( $(date +%s) - t0 ))s"
