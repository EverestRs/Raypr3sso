#!/usr/bin/env bash
# Delivery-plate HTTP/rig contract check (README §13.26).
#
# Verifies, for each static delivery plate, that
#   * the showcase process rejects other models with 409/showcaseModel,
#   * a session publishes the preset's spp / canvas / maxDepth / NEE K /
#     adaptive budget / exposure (the values the browser now consumes),
#   * the startup rig is the plate's own preset (no combined/interior leaks),
#   * interior preset cameras keep their PnP roll.
# It never waits for a scene load: sessions are created and the server is
# killed immediately after the JSON is read.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

TOKEN=deliverycheck
PORT_BASE=${PORT_BASE:-9360}
OUT=output_ext/delivery_check
mkdir -p "$OUT"
fail=0
PIDS=()

cleanup() {
  for pid in "${PIDS[@]:-}"; do kill -9 "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT

check_plate() {
  local plate=$1 model=$2 port=$3 expect_preset=$4
  local dir="$OUT/$plate"
  mkdir -p "$dir"
  RENDER_SHOWCASE_MODEL="$model" RENDER_TOKEN="$TOKEN" \
    ./build/render_server 127.0.0.1 "$port" > "$dir/server.log" 2>&1 &
  local pid=$!
  PIDS+=("$pid")

  local ok=1
  for _ in $(seq 100); do
    curl -s -H "Authorization: Bearer $TOKEN" \
      "http://127.0.0.1:$port/api/health" >/dev/null 2>&1 && break
    sleep 0.1
  done

  local other_code
  other_code=$(curl -s -o "$dir/other.json" -w '%{http_code}' \
    -H "Authorization: Bearer $TOKEN" -X POST \
    "http://127.0.0.1:$port/api/sessions" -d '{"model":"bistro"}')
  if [ "$other_code" != 409 ]; then
    echo "  FAIL: other model -> $other_code (want 409)"; ok=0
  fi

  curl -s -H "Authorization: Bearer $TOKEN" -X POST \
    "http://127.0.0.1:$port/api/sessions" -d "{\"model\":\"$model\"}" \
    > "$dir/session.json"
  local sid
  sid=$(python3 - "$dir/session.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1])).get('sessionId',''))
PY
)
  if [ -z "$sid" ]; then
    echo "  FAIL: no sessionId: $(cat "$dir/session.json")"; ok=0
  else
    curl -s -H "Authorization: Bearer $TOKEN" \
      "http://127.0.0.1:$port/api/sessions/$sid" > "$dir/status.json"
  fi
  kill -9 "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true

  if [ -n "$sid" ] && [ -s "$dir/status.json" ]; then
  python3 - "$dir/session.json" "$dir/status.json" "$expect_preset" <<'PY'
import json,sys
sess_path, status_path, want_preset = sys.argv[1:4]
want = {
    'interior':  dict(spp=4096, maxDepth=16, neeK=4, adaptive=False, exposure=0.85),
    'interior2': dict(spp=4096, maxDepth=16, neeK=4, adaptive=False, exposure=0.85),
    'daylight':  dict(spp=2048, maxDepth=12, neeK=2, adaptive=True,  exposure=0.65),
    'daylight2': dict(spp=2048, maxDepth=12, neeK=2, adaptive=True,  exposure=0.65),
}
w = want[want_preset]
sess = json.load(open(sess_path))
d = sess['renderDefaults']
status = json.load(open(status_path)) if __import__('os').path.getsize(status_path) else {}
errs = []
def chk(name, got, exp):
    if got != exp: errs.append(f'{name}={got!r} want {exp!r}')
chk('preset', d['preset'], want_preset)
chk('width', d['width'], 1920)
chk('height', d['height'], 1061)
for k, v in w.items(): chk(k, d[k], v)
chk('status.preset', status.get('preset'), want_preset)
up = status.get('camera', {}).get('up', [0, 1, 0])
if want_preset.startswith('interior'):
    if abs(up[0]) < 0.05: errs.append(f'interior camera up lost its roll: {up}')
else:
    if abs(up[0]) > 1e-4 or abs(up[2]) > 1e-4: errs.append(f'exterior camera up not world-up: {up}')
if d['adaptive']:
    chk('adaptiveMin', d['adaptiveMin'], 48)
    chk('adaptiveCheck', d['adaptiveCheck'], 8)
else:
    chk('adaptiveMin', d['adaptiveMin'], 0)
print('  defaults/status: ' + ('PASS' if not errs else 'FAIL: ' + '; '.join(errs)))
sys.exit(1 if errs else 0)
PY
  [ $? -ne 0 ] && ok=0
  else
    ok=0
  fi

  local rig_line="startup rig:$expect_preset"
  if ! grep -q "$rig_line" "$dir/server.log"; then
    echo "  FAIL: startup log has no '$rig_line'"; ok=0
  fi
  if [ "$expect_preset" = "interior2" ]; then
    if ! grep -q "RENDER_CURVE=0.021,0.005" "$dir/server.log"; then
      echo "  FAIL: interior2 curve not installed"; ok=0
    fi
  elif [ "$expect_preset" = "daylight" ]; then
    grep -q "RENDER_GRAIN=5" "$dir/server.log" || { echo "  FAIL: daylight grain 5 missing"; ok=0; }
  elif [ "$expect_preset" = "daylight2" ]; then
    grep -q "RENDER_GRAIN=6" "$dir/server.log" || { echo "  FAIL: daylight2 grain 6 missing"; ok=0; }
  elif [ "$expect_preset" = "interior" ]; then
    grep -q "RENDER_WINE_FIDELITY=1" "$dir/server.log" || { echo "  FAIL: wine fidelity missing"; ok=0; }
  fi
  if [ "$ok" = 1 ]; then echo "  PASS"; else fail=1; fi
}

echo "--- interior1 (bistro-interior-delivery, preset interior) ---"
check_plate interior1 bistro-interior-delivery $((PORT_BASE + 0)) interior
echo "--- interior2 (bistro-interior2-delivery, preset interior2) ---"
check_plate interior2 bistro-interior2-delivery $((PORT_BASE + 1)) interior2
echo "--- exterior1 (bistro-delivery, preset daylight) ---"
check_plate exterior1 bistro-delivery $((PORT_BASE + 2)) daylight
echo "--- exterior2 (bistro-delivery2, preset daylight2) ---"
check_plate exterior2 bistro-delivery2 $((PORT_BASE + 3)) daylight2

echo "--- default mode rejects delivery plates ---"
PORT=$((PORT_BASE + 4))
mkdir -p "$OUT/default"
RENDER_TOKEN="$TOKEN" ./build/render_server 127.0.0.1 "$PORT" \
  > "$OUT/default/server.log" 2>&1 &
pid=$!
PIDS+=("$pid")
for _ in $(seq 100); do
  curl -s -H "Authorization: Bearer $TOKEN" \
    "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1 && break
  sleep 0.1
done
code=$(curl -s -o "$OUT/default/plate.json" -w '%{http_code}' \
  -H "Authorization: Bearer $TOKEN" -X POST \
  "http://127.0.0.1:$PORT/api/sessions" -d '{"model":"bistro-interior-delivery"}')
if [ "$code" = 409 ] && grep -q "delivery_mode_required" "$OUT/default/plate.json"; then
  echo "  PASS"
else
  echo "  FAIL: default mode plate -> $code $(cat "$OUT/default/plate.json")"; fail=1
fi
# The default startup sequence must stay interior -> daylight -> combined.
seq=$(grep -oE '^\[startup rig:[a-z0-9]+\]' "$OUT/default/server.log" | uniq | tr '\n' ' ')
if [ "$seq" = "[startup rig:interior] [startup rig:daylight] [startup rig:bistro] " ]; then
  echo "  PASS: startup rig sequence unchanged"
else
  echo "  FAIL: startup rig sequence: $seq"; fail=1
fi
kill -9 "$pid" 2>/dev/null || true
wait "$pid" 2>/dev/null || true

if [ "$fail" = 0 ]; then
  echo "ALL DELIVERY PLATE CHECKS PASS"
  exit 0
fi
echo "DELIVERY PLATE CHECKS FAILED (logs in $OUT)"
exit 1
