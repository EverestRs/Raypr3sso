#!/bin/bash
# Static-delivery plate browser (README §13.26).
#
# Each plate is served by its OWN render_server process: the plate rigs are
# process-global (sky/lamp/material bakes at scene load + curve/grain at
# encode), so one process cannot serve two looks without diverging from the
# delivered frame. This script starts the requested plate(s), the static file
# server, and opens the viewer on the first one.
#
#   scripts/delivery_browser.sh interior1
#   scripts/delivery_browser.sh exterior1
#   scripts/delivery_browser.sh interior1,exterior1   # adds a plate switcher
#
# Plate -> showcase model / preset:
#   interior1  bistro-interior-delivery   preset interior   (Falcor plate 1)
#   interior2  bistro-interior2-delivery  preset interior2  (Falcor plate 2)
#   exterior1  bistro-delivery            preset daylight   (daylight plate 1)
#   exterior2  bistro-delivery2           preset daylight2  (daylight plate 2)
#
# VRAM: a visited plate keeps its full scene resident (interior Wine ~15 GB,
# exterior ~? GB). Prefer one plate at a time on a 16 GB card; the comma form
# is for 32 GB+ machines.
set -euo pipefail
cd "$(dirname "$0")/.."

PLATES=${PLATES:-${1:-exterior1}}
TOKEN=${TOKEN:-devtoken}
WEB=${WEB:-8080}
PORT_BASE=${PORT_BASE:-9151}
OPEN=${OPEN:-first}          # first | none | <plate id>
LOG_DIR=output_ext/delivery_browser
mkdir -p "$LOG_DIR"
WEBPID=""
PIDS=()

plate_model() {
  case "$1" in
    interior1) echo "bistro-interior-delivery" ;;
    interior2) echo "bistro-interior2-delivery" ;;
    exterior1) echo "bistro-delivery" ;;
    exterior2) echo "bistro-delivery2" ;;
    *) return 1 ;;
  esac
}

plate_port() {
  case "$1" in
    interior1) echo "${PORT_BASE:-9151}" ;;
    interior2) echo $(( ${PORT_BASE:-9151} + 1 )) ;;
    exterior1) echo $(( ${PORT_BASE:-9151} + 2 )) ;;
    exterior2) echo $(( ${PORT_BASE:-9151} + 3 )) ;;
    *) return 1 ;;
  esac
}

cleanup() {
  # SIGTERM's handler joins threads from a signal handler and can wedge (the
  # server has no state to flush), so force-kill for a deterministic exit.
  for pid in "${PIDS[@]:-}"; do kill -9 "$pid" 2>/dev/null || true; done
  [ -n "$WEBPID" ] && kill "$WEBPID" 2>/dev/null || true
}
trap cleanup EXIT
trap 'cleanup; exit 143' TERM
trap 'cleanup; exit 130' INT

if ! command -v nvidia-smi >/dev/null 2>&1; then
  echo "错误: 未找到 nvidia-smi —— 交付浏览需要 NVIDIA GPU（CUDA 12.x）"; exit 1
fi
if ! command -v ss >/dev/null 2>&1; then
  echo "错误: 未找到 ss（iproute2），无法检查端口"; exit 1
fi

IFS=',' read -r -a REQUESTED <<< "$PLATES"
if [ "${#REQUESTED[@]}" -gt 1 ]; then
  echo "提示: 一次启动 ${#REQUESTED[@]} 个 plate；每个被访问的 plate 会常驻显存，"
  echo "      16GB 卡建议一次只开一个。"
fi

PLATES_PARAM=""
FIRST_URL=""
for plate in "${REQUESTED[@]}"; do
  plate=$(echo "$plate" | tr -d '[:space:]')
  [ -z "$plate" ] && continue
  if ! model=$(plate_model "$plate"); then
    echo "错误: 未知 plate '$plate'（可用: interior1 interior2 exterior1 exterior2）"
    exit 2
  fi
  port=$(plate_port "$plate")
  log="$LOG_DIR/$plate.log"

  if ss -tln 2>/dev/null | grep -q ":$port "; then
    echo "端口 $port 已有服务，复用（预期 showcase=$model）"
    have=$(curl -s "http://127.0.0.1:$port/api/health" \
             -H "Authorization: Bearer $TOKEN" 2>/dev/null || true)
    if ! echo "$have" | grep -q "\"showcaseModel\":\"$model\""; then
      echo "错误: 端口 $port 上的服务不是 $model（$have）"; exit 3
    fi
  else
    echo "启动 $plate: $model -> 127.0.0.1:$port（日志 $log）"
    # Preview chain on the GPU (display post + OIDN device buffers): drag
    # frames ~0.8s instead of ~1.5s. Delivery byte-identity is untouched —
    # the delivery submit carries parity:1, which forces the CPU display
    # chain + CPU OIDN regardless of these env flags.
    # Long TTL: the browser is the only keepalive; a 900s idle GC would
    # silently rebuild the session mid-review (gen reset, re-load stutter).
    RENDER_SHOWCASE_MODEL="$model" RENDER_TOKEN="$TOKEN" RENDER_OIDN=1 \
      RENDER_POST_GPU=1 RENDER_OIDN_DEVICE=gpu RENDER_SESSION_TTL=7200 \
      ./build/render_server 127.0.0.1 "$port" > "$log" 2>&1 &
    PIDS+=("$!")
  fi
  for _ in $(seq 100); do
    curl -s "http://127.0.0.1:$port/api/health" \
         -H "Authorization: Bearer $TOKEN" >/dev/null 2>&1 && break
    sleep 0.2
  done

  PLATES_PARAM="${PLATES_PARAM:+$PLATES_PARAM,}$plate:$port"
  if [ -z "$FIRST_URL" ]; then
    FIRST_URL="http://127.0.0.1:$WEB/threejs/index.html?remote=http://127.0.0.1:$port&model=$model&token=$TOKEN"
  fi
done

if [ -z "$FIRST_URL" ]; then echo "错误: 没有可用的 plate"; exit 2; fi

# 静态页（复用已占用的端口）
if ss -tln 2>/dev/null | grep -q ":$WEB "; then
  echo "端口 $WEB 已有静态页，复用"
else
  python3 scripts/nocache_http.py "$WEB" >/dev/null 2>&1 &
  WEBPID=$!
fi

# Plate switcher (only meaningful with 2+ servers; harmless otherwise).
if [ -n "$PLATES_PARAM" ]; then
  FIRST_URL="$FIRST_URL&plates=$PLATES_PARAM"
fi

echo ""
echo "  交付浏览: $FIRST_URL"
echo "  交互: 左键拖动视角 · WASD 移动 · Q/E 升降 · 滚轮 FOV；停手自动精修"
echo "  交付帧: 右上设置面板底部按钮（与静态交付同配置，完成后自动下载 PNG）"
echo "  服务端日志: $LOG_DIR/<plate>.log"
echo ""

case "$OPEN" in
  none) ;;
  first) command -v xdg-open >/dev/null 2>&1 && xdg-open "$FIRST_URL" >/dev/null 2>&1 || true ;;
  *)
    model=$(plate_model "$OPEN") || { echo "错误: OPEN 未知 plate '$OPEN'"; exit 2; }
    find_port=""
    for pair in $(echo "$PLATES_PARAM" | tr ',' ' '); do
      if [ "${pair%%:*}" = "$OPEN" ]; then find_port=${pair##*:}; fi
    done
    if [ -z "$find_port" ]; then
      echo "错误: OPEN='$OPEN' 不在本次启动的 plate 列表里"; exit 2
    fi
    if command -v xdg-open >/dev/null 2>&1; then
      xdg-open "http://127.0.0.1:$WEB/threejs/index.html?remote=http://127.0.0.1:$find_port&model=$model&token=$TOKEN&plates=$PLATES_PARAM" >/dev/null 2>&1 || true
    fi
    ;;
esac

# Foreground: keep the servers alive until Ctrl-C.
if [ "${#PIDS[@]}" -gt 0 ]; then
  wait "${PIDS[0]}"
else
  echo "（所有服务端均已由外部启动——按 Ctrl-C 退出本脚本）"
  sleep infinity
fi
