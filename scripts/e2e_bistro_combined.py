#!/usr/bin/env python3
"""Browser E2E: combined interior+exterior bistro (model=bistro).
First-person control scheme (2026-12-05): wheel = FOV zoom (camera does not
move), WASD = horizontal movement, Q/E = height, left drag = look. The test
zooms with the wheel, descends with Q, aims at the door with a drag, walks
in with W (through the door aperture), asserts the automatic eye-height
sink and the indoor exposure tier, then walks back out with S."""
import base64, json, math, os, signal, socket, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import e2e_cdp_helper as cdp_check
from e2e_cdp_helper import Cdp  # reuse Ws/Cdp (drag/wheel/screenshot/evaluate)

CHROME_PORT = 9223
RENDER_PORT = 9152
TOKEN = "e2etoken"
cdp_check.CHROME_PORT = CHROME_PORT  # Cdp reads the module global at call time
PAGE = (f"http://127.0.0.1:8080/threejs/index.html"
        f"?remote=http://127.0.0.1:{RENDER_PORT}&model=bistro"
        f"&dragMs=150&idleMs=500&token={TOKEN}")
OUT = tempfile.mkdtemp(prefix="e2e_bistro_")

def stat(png):
    from PIL import Image
    im = Image.open(png).convert("L")
    px = list(im.getdata())
    return sum(px) / len(px) / 255

def main():
    server = subprocess.Popen(
        ["./build/render_server", "127.0.0.1", str(RENDER_PORT)],
        cwd=REPO,
        env=dict(os.environ, RENDER_TOKEN=TOKEN),
        stdout=open(f"{OUT}/bistro_server.log", "wb"), stderr=subprocess.STDOUT)
    httpd = subprocess.Popen([sys.executable, "-m", "http.server", "8080"],
                             cwd=REPO,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    profile = os.path.join(OUT, "profile")
    subprocess.run(["rm", "-rf", profile])
    chrome = subprocess.Popen([
        "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
        f"--remote-debugging-port={CHROME_PORT}", f"--user-data-dir={profile}",
        "--window-size=1280,800", "about:blank"],
        stdout=open(f"{OUT}/chrome.log","wb"), stderr=subprocess.STDOUT)
    try:
        import urllib.error
        for _ in range(75):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{CHROME_PORT}/json/version", timeout=1)
                break
            except Exception:
                if chrome.poll() is not None:
                    print(open(f"{OUT}/chrome.log",errors="replace").read()[-1500:])
                    raise SystemExit(f"chrome exited early code={chrome.returncode}")
                time.sleep(0.4)
        else:
            print("chrome debug port wait timed out; chrome.log tail:")
            print(open(f"{OUT}/chrome.log",errors="replace").read()[-1500:])
        cdp = Cdp()
        cdp.cmd("Page.enable")
        cdp.cmd("Page.navigate", url=PAGE)
        print("page opened; waiting for combined scene (load ~1-2 min)...")
        status = ""
        for poll in range(300):
            time.sleep(2)
            status = cdp.evaluate(
                "JSON.stringify((() => {"
                "  const st = [...document.querySelectorAll('div')]"
                "    .map(d => d.textContent).find(t => t && t.startsWith('remote:'));"
                "  return st || '';"
                "})())") or ""
            if "spp" in status or "done" in status:
                break
            if poll % 10 == 0:
                print(f"  [{poll*2}s] {status}", flush=True)
        print("status:", status)
        assert "spp" in status or "done" in status, f"never ready: {status}"
        # wait for the IDLE refine chain to finish (low-spp previews are
        # noisy in the dim interior; compare the refined frames)
        for _ in range(120):
            status = cdp.evaluate(
                "JSON.stringify((() => {"
                "  const st = [...document.querySelectorAll('div')]"
                "    .map(d => d.textContent).find(t => t && t.startsWith('remote:'));"
                "  return st || '';"
                "})())") or ""
            if "done spp 128" in status or "done spp" not in status and "spp 128" in status:
                break
            time.sleep(1)
        print("outside status after refine:", status)
        ov = json.loads(cdp.evaluate(
            "JSON.stringify((() => {"
            "  const img = [...document.querySelectorAll('img')].find(i => i.style.zIndex === '10');"
            "  return { hidden: img ? img.hidden : null, naturalWidth: img ? img.naturalWidth : null,"
            "           complete: img ? img.complete : null,"
            "           src: img ? img.src.slice(-40) : null,"
            "           rect: img ? [img.getBoundingClientRect().width, img.getBoundingClientRect().height] : null };"
            "})())"))
        print("overlay state (outside):", ov)
        dbg = json.loads(cdp.evaluate(
            "JSON.stringify((() => JSON.stringify(window.__remoteDebug || {}))())"))
        print("client debug:", dbg)
        time.sleep(1)
        cdp.screenshot(f"{OUT}/bistro_1_outside.png")
        outside_mean = stat(f"{OUT}/bistro_1_outside.png")
        print(f"outside frame mean brightness: {outside_mean:.3f}")

        print("--- first-person controls: wheel = FOV zoom ---")

        def remote_debug():
            raw = cdp.evaluate("JSON.stringify(window.__remoteDebug||null)")
            return json.loads(raw) if raw else {}

        def cam_state():
            d = remote_debug()
            cam = (d.get("lastCamera") or {}).get("position")
            if not cam:
                return d, None, None
            if all(mn[a] <= cam[a] <= mx[a] for a in range(3)):
                depth = min(min(cam[a] - mn[a], mx[a] - cam[a]) for a in range(3))
            else:
                depth = -max(max(mn[a] - cam[a], cam[a] - mx[a], 0) for a in range(3))
            return d, cam, depth

        dbg = remote_debug()
        box = dbg.get("autoExposure") or {}
        assert box.get("indoor"), f"no indoor exposure tier: {box}"
        mn, mx = box["min"], box["max"]
        entry = dbg.get("entryBox")
        assert entry, "no entry aperture published"
        emin, emax = entry["min"], entry["max"]
        exp0 = dbg.get("lastExposure")
        print("indoor box:", mn, mx)
        print("entry aperture:", emin, emax, "outside exposure:", exp0)
        assert exp0 is not None and exp0 < 1.0, \
            f"street should use the outdoor exposure, got {exp0}"

        # 1) 滚轮 = FOV 变焦，不能移动相机
        d0 = remote_debug()
        pos0 = (d0.get("lastCamera") or {}).get("position")
        fov0 = ((d0.get("lastPayload") or {}).get("camera") or {}).get("fov")
        assert pos0 and fov0, f"missing baseline pose/fov: {d0.get('lastPayload')}"
        for _ in range(3):
            cdp.wheel(640, 400, -120)
            time.sleep(0.15)
        time.sleep(1.2)
        d1 = remote_debug()
        pos1 = (d1.get("lastCamera") or {}).get("position")
        fov1 = ((d1.get("lastPayload") or {}).get("camera") or {}).get("fov")
        print(f"wheel zoom: fov {fov0:.2f} -> {fov1:.2f}, pos {pos0} -> {pos1}")
        assert fov1 is not None and fov1 < fov0 - 3.0, \
            f"wheel did not zoom the lens: {fov0} -> {fov1}"
        assert all(abs(pos0[i] - pos1[i]) < 0.02 for i in range(3)), \
            f"wheel moved the camera: {pos0} -> {pos1}"
        for _ in range(3):                 # 恢复原 FOV，避免影响构图
            cdp.wheel(640, 400, 120)
            time.sleep(0.15)
        time.sleep(0.8)

        # 2) Q 下降到门洞上方（Q/E 是高度轴，W/S 是水平移动）
        print("--- keyboard descent (Q) to door height ---")
        cdp.key_event("keyDown", "KeyQ", "q", 81)
        time.sleep(1.4)
        cdp.key_event("keyUp", "KeyQ", "q", 81)
        time.sleep(0.8)
        d = remote_debug()
        cam = (d.get("lastCamera") or {}).get("position")
        print("after Q:", cam)
        assert cam and 1.8 < cam[1] < 3.0, f"Q descent failed: {cam}"

        # 3) 左键拖动瞄准门洞中心，然后按住 W (+Shift) 走进去
        ls = d.get("lookState") or [0.0, 0.0]
        tx = (emin[0] + emax[0]) * 0.5
        tz = (emin[2] + emax[2]) * 0.5
        yaw_target = math.atan2(-(tx - cam[0]), -(tz - cam[2]))
        dx_px = int(round((ls[0] - yaw_target) / 0.0035))
        dx_px = max(-300, min(300, dx_px))
        print(f"aim: yaw {ls[0]:.3f} -> target {yaw_target:.3f} (drag {dx_px}px)")
        cdp.drag(640, 400, 640 + dx_px, 400, steps=6)
        time.sleep(0.6)
        ls2 = remote_debug().get("lookState") or [0.0, 0.0]
        assert abs(ls2[0] - yaw_target) < 0.03, \
            f"drag look failed: yaw {ls2[0]:.3f} vs target {yaw_target:.3f}"

        print("--- walk IN with W (Shift) through the door ---")
        cdp.key_event("keyDown", "ShiftLeft", "Shift", 16)
        cdp.key_event("keyDown", "KeyW", "w", 87)
        samples, entered = [], False
        for _ in range(80):
            time.sleep(0.1)
            d, cam, depth = cam_state()
            if cam:
                samples.append(cam)
            if cam and cam[0] > mn[0]:
                entered = True
                break
        cdp.key_event("keyUp", "KeyW", "w", 87)
        cdp.key_event("keyUp", "ShiftLeft", "Shift", 16)
        assert entered, f"walk never entered the interior; last={samples[-1:]}"

        # 穿越前墙平面（entryMin[0]）的插值位置必须落在门洞矩形内。
        wall = emin[0]
        cross = None
        for a, b in zip(samples, samples[1:]):
            if a[0] < wall <= b[0]:
                t = (wall - a[0]) / (b[0] - a[0])
                cross = [a[k] + (b[k] - a[k]) * t for k in range(3)]
                break
        assert cross, f"never crossed the facade plane (x={wall}); path={samples}"
        cx, cy, cz = cross
        print(f"crossed facade plane at y={cy:.2f} z={cz:.2f} "
              f"(aperture y {emin[1]}..{emax[1]}, z {emin[2]}..{emax[2]})")
        assert emin[1] - 0.15 <= cy <= emax[1] + 0.15, \
            f"crossed above/below the door aperture: y={cy:.2f}"
        assert emin[2] - 0.15 <= cz <= emax[2] + 0.15, \
            f"crossed beside the door aperture: z={cz:.2f}"

        # 进门后应自动下沉到步行高度（不需要继续操作）
        for _ in range(40):
            d = remote_debug()
            if d.get("sinkY") is not None:
                break
            time.sleep(0.15)
        sink_y = d.get("sinkY")
        assert d.get("autoSink", 0) >= 1 and sink_y is not None, \
            (f"auto-sink did not run (autoSink={d.get('autoSink')}, "
             f"sinkY={sink_y}, sinkState={d.get('sinkState')}, "
             f"liveCam={d.get('liveCam')})")
        assert 1.6 <= sink_y <= 1.85, f"auto-sink landed at y={sink_y:.2f}"
        print(f"auto-sink: y -> {sink_y:.2f} (walk height 1.70)")

        # 继续 W 走深一点，让曝光过渡带走满（内 1.5m 才到 2.4）
        cdp.key_event("keyDown", "KeyW", "w", 87)
        time.sleep(1.2)
        cdp.key_event("keyUp", "KeyW", "w", 87)
        time.sleep(0.9)
        d, cam, depth = cam_state()
        exp_in = d.get("lastExposure")
        print(f"inside: cam={cam} depth={depth} exposure={exp_in}")
        assert depth is not None and depth > 1.0, f"not deep enough: {depth}"
        assert exp_in is not None and exp_in > 2.2, \
            f"indoor exposure tier not applied (exp={exp_in})"

        for _ in range(150):           # drag frame + idle refine chain
            status = cdp.evaluate(
                "JSON.stringify((() => {"
                "  const st = [...document.querySelectorAll('div')]"
                "    .map(d => d.textContent).find(t => t && t.startsWith('remote:'));"
                "  return st || '';"
                "})())") or ""
            if "done spp 128" in status:
                break
            time.sleep(1)
        print("inside status after refine:", status)
        ov2 = json.loads(cdp.evaluate(
            "JSON.stringify((() => {"
            "  const img = [...document.querySelectorAll('img')].find(i => i.style.zIndex === '10');"
            "  return { hidden: img ? img.hidden : null, src: img ? img.src.slice(-40) : null };"
            "})())"))
        print("overlay state (inside):", ov2)
        dbg2 = remote_debug()
        print("client debug after zoom:", dbg2)
        time.sleep(1)
        cdp.screenshot(f"{OUT}/bistro_2_inside.png")
        inside_mean = stat(f"{OUT}/bistro_2_inside.png")
        print(f"inside frame mean brightness: {inside_mean:.3f}")

        print("--- walk OUT with S back to the street ---")
        cdp.key_event("keyDown", "KeyS", "s", 83)
        out_samples, exited = [], False
        for _ in range(60):
            time.sleep(0.12)
            d, cam, depth = cam_state()
            if cam:
                out_samples.append(cam)
            if depth is not None and depth < -2.0:
                exited = True
                break
        cdp.key_event("keyUp", "KeyS", "s", 83)
        assert exited, f"walk never returned to the street; last={out_samples[-1:]}"
        time.sleep(0.8)
        d, cam, depth = cam_state()
        exp_out = d.get("lastExposure")
        assert exp_out is not None and exp_out < 1.0, \
            f"outdoor exposure not restored (exp={exp_out})"
        print(f"returned to street: cam={cam} depth={depth:.2f}m "
              f"exposure={exp_out:.2f}")

        state = json.loads(cdp.evaluate(
            "JSON.stringify((() => {"
            "  const st = [...document.querySelectorAll('div')]"
            "    .map(d => d.textContent).find(t => t && t.startsWith('remote:'));"
            "  const img = [...document.querySelectorAll('img')].find(i => i.style.zIndex === '10');"
            "  return { status: st, naturalWidth: img ? img.naturalWidth : 0 };"
            "})())"))
        print("final state:", state)
        assert state["naturalWidth"] > 0, "preview overlay missing"
        # 默认机位是白天街面；W 从门洞走进室内后曝光档提亮、出门恢复。
        ok = inside_mean > 0.2 and 0.35 < outside_mean < 0.9
        print("PASS" if ok else "FAIL",
              f"— outside {outside_mean:.3f} (daylight) inside {inside_mean:.3f} (auto-brightened)")
        return 0 if ok else 1
    finally:
        for p in (chrome, httpd, server):
            p.terminate()
        for p in (chrome, httpd, server):
            try: p.wait(timeout=5)
            except Exception: p.kill()

if __name__ == "__main__":
    sys.exit(main())
