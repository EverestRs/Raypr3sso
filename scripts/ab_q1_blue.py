#!/usr/bin/env python3
"""Q1 blue-window A/B — reproducible experiment for the 2026-11-25 diagnosis.

Question: the daylight plate's window panes read bright blue (and the tint
bleeds into shadow/sun boundaries); the official plate's windows are dark.
Diagnosis: the standalone BistroExterior has no interior behind the glass, so
the dielectric panes transmit the HDRI sky. Three candidate fixes:

  ①  use the combined scene for delivery (interior blocks the sky)
  ②  force glass opacity >= 0.99 + eta=1 (panes become opaque + reflective).
      MEASURED RESULT: no effect on the visible panes — the exterior FBX has
      no glass geometry at the window openings (the blue is the empty shell's
      interior walls lit by skylight). Kept for completeness; see RESULTS.md.
  ③  reduce the blue grading (SKY_TINT blue 1.22 -> 1.05, SPLIT_COOL .07 -> .03)

Variants (all: official PnP pose, 480x265, 320 spp budget, OIDN):

  V0   baseline        standalone, `daylight` preset rig (as shipped)
  V1   ③ only          standalone + tint/split override
  V2   ② only          standalone + RENDER_GLASS_OPACITY=0.99
  V2b  ②+③            standalone + both
  V3s  ① control       standalone rendered with the COMBINED-street rig
                       (isolates the scene change from the rig change)
  V3   ①              combined scene via render_server (bistro preset)

Outputs (output_gpu/ab_q1_blue/):
  V*.png, contact_sheet.png, metrics.txt, RESULTS.md (findings)

Key result (2026-11-25, paired at V0's blue-pixel mask):
  official pane B/G 1.473 | V0 2.234 | ③ 2.073 | ② 2.175 | ① combined 1.460
  => ① is the real fix; ③ is a ~7% grade mitigation; ② is inapplicable.

Usage: python3 -I scripts/ab_q1_blue.py [--skip-combined]
"""
import json, os, re, subprocess, sys, time, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "build/Raypr3sso")
SERVER = os.path.join(REPO, "build/render_server")
OUT = os.path.join(REPO, "output_gpu/ab_q1_blue")
CAM_POS = "-23.011794 6.429860 -0.190645"
CAM_DIR = "0.965115 -0.260518 0.026140"
CAM_FOV = "37.8505"
EXPOSURE = "0.6535"
W, H, SPP = 480, 265, 320
SKIP_COMBINED = "--skip-combined" in sys.argv


def parse_rig(name):
    """Extract the "K=V" list of an `inline const char* const k<Name>[]`
    array from scene_presets.h so this script follows the shipped rigs."""
    src = open(os.path.join(REPO, "src/scene_presets.h")).read()
    m = re.search(r"inline const char\* const " + name + r"\[\] = \{(.*?)\n\};",
                  src, re.S)
    if not m:
        return {}
    rig = {}
    for kv in re.findall(r'"([^"]+)"', m.group(1)):
        if "=" in kv:
            k, v = kv.split("=", 1)
            rig[k] = v
    return rig


def console_render(tag, env_overrides, use_preset_rig="daylight"):
    outdir = os.path.join(OUT, tag)
    os.makedirs(outdir, exist_ok=True)
    script = []
    if use_preset_rig:
        script.append(f"preset {use_preset_rig} rig")
    script += [
        "create model bext models/Bistro_v5_2 BistroExterior.fbx "
        "models/Bistro_v5_2/qwantani_azm55_4k.hdr",
        "create args a1", str(W), str(H), str(SPP), "12", EXPOSURE,
        CAM_POS, CAM_DIR, CAM_FOV, outdir,
        "render bext a1 gpu", "exit", "",
    ]
    env = dict(os.environ)
    for k, v in env_overrides.items():
        env[k] = v
    r = subprocess.run([BIN], cwd=REPO, env=env, input="\n".join(script),
                       capture_output=True, text=True)
    pngs = sorted(p for p in os.listdir(outdir) if p.endswith(".png"))
    if not pngs:
        sys.stderr.write(r.stdout[-2000:] + r.stderr[-3000:])
        raise RuntimeError(f"{tag}: console render produced no PNG")
    return os.path.join(outdir, pngs[-1])


def server_render_combined(tag, port=9195):
    outdir = os.path.join(OUT, tag)
    os.makedirs(outdir, exist_ok=True)
    token = "devtoken"
    def req(method, path, body=None, binary=False):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                   method=method,
                                   headers={"Authorization": f"Bearer {token}",
                                            "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=180) as resp:
            raw = resp.read()
            return raw if binary else json.loads(raw.decode())
    log = open(os.path.join(outdir, "server.log"), "wb")
    env = dict(os.environ, RENDER_TOKEN=token, RENDER_OIDN="1")
    srv = subprocess.Popen([SERVER, "127.0.0.1", str(port)], cwd=REPO, env=env,
                           stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                req("GET", "/api/health"); break
            except Exception:
                time.sleep(0.3)
        sid = req("POST", "/api/sessions", {"model": "bistro"})["sessionId"]
        for _ in range(1800):
            st = req("GET", f"/api/sessions/{sid}")
            if st.get("state") == "ready":
                break
            if st.get("state") == "failed":
                raise RuntimeError(f"scene load failed: {st}")
            time.sleep(2)
        cam = {"position": [float(x) for x in CAM_POS.split()],
               "direction": [float(x) for x in CAM_DIR.split()],
               "up": [0, 1, 0], "fov": float(CAM_FOV)}
        rid = req("POST", f"/api/sessions/{sid}/render",
                  {"width": W, "height": H, "sppBudget": SPP, "maxDepth": 12,
                   "denoise": 1, "camera": cam})["renderId"]
        for _ in range(1800):
            st = req("GET", f"/api/renders/{rid}")
            if st.get("state") == "completed":
                break
            if st.get("state") in ("failed", "cancelled"):
                raise RuntimeError(f"render failed: {st}")
            time.sleep(3)
        png = None
        for _ in range(30):
            try:
                png = req("GET", f"/api/renders/{rid}/image", binary=True); break
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                time.sleep(2)
        path = os.path.join(outdir, "render.png")
        open(path, "wb").write(png)
        return path
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:
            srv.kill()


def metrics(path, size=(W, H)):
    from PIL import Image
    import numpy as np
    im = Image.open(path).convert("RGB")
    if size and im.size != size:
        im = im.resize(size, Image.LANCZOS)   # official plate: same canvas
    a = np.asarray(im, dtype=np.float64) / 255.0
    ex = a[:, :, 2] - 0.5 * (a[:, :, 0] + a[:, :, 1])
    mx, mn = a.max(2), a.min(2)
    sat = np.where(mx > 1e-6, (mx - mn) / (mx + 1e-9), 0)
    lum = a @ np.array([0.2126, 0.7152, 0.0722])
    h, w, _ = a.shape
    def region(x0, y0, x1, y1):
        return a[int(y0*h):int(y1*h), int(x0*w):int(x1*w)].reshape(-1, 3).mean(0)
    panes = region(0.10, 0.45, 0.45, 0.75)
    facade = region(0.05, 0.20, 0.45, 0.45)
    return {
        "bluePx": int((ex > 0.35).sum()),
        "blueMean": float(ex.mean()),
        "satMean": float(sat.mean()),
        "satP90": float(np.percentile(sat, 90)),
        "lumaMean": float(lum.mean()),
        "paneRGB": tuple(round(float(v), 3) for v in panes),
        "facadeRGB": tuple(round(float(v), 3) for v in facade),
    }


def contact_sheet(paths, labels, out):
    from PIL import Image, ImageDraw
    ims = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        if im.size != (W, H):
            im = im.resize((W, H), Image.LANCZOS)
        ims.append(im)
    cols = 2
    rows = (len(ims) + 1) // 2
    labelH = 18
    canvas = Image.new("RGB", (W * cols + 8 * (cols + 1),
                               (H + labelH) * rows + 8 * (rows + 1)), (18, 18, 22))
    d = ImageDraw.Draw(canvas)
    for i, (im, lab) in enumerate(zip(ims, labels)):
        cx, cy = i % cols, i // cols
        x = 8 + cx * (W + 8)
        y = 8 + cy * (H + labelH + 8)
        canvas.paste(im, (x, y + labelH))
        d.text((x, y), lab, fill=(220, 220, 230))
    canvas.save(out)


def main():
    os.makedirs(OUT, exist_ok=True)
    combined_rig = parse_rig("kCombinedRig")
    street_rig = parse_rig("kCombinedStreetRig")
    v3s_env = dict(combined_rig)
    v3s_env.update(street_rig)          # street profile overrides the base rig
    v3s_env.pop("RENDER_CURVE", v3s_env.get("RENDER_CURVE"))
    # no curve on the combined path? keep whatever the merged rig says.

    variants = [
        ("V0_baseline", {}),
        ("V1_tint_split", {"RENDER_SKY_TINT": "0.80 0.92 1.05",
                           "RENDER_SPLIT_COOL": "0.03"}),
        ("V2_glass", {"RENDER_GLASS_OPACITY": "0.99"}),
        ("V2b_glass_tint", {"RENDER_GLASS_OPACITY": "0.99",
                            "RENDER_SKY_TINT": "0.80 0.92 1.05",
                            "RENDER_SPLIT_COOL": "0.03"}),
        ("V3s_combined_rig", v3s_env),   # standalone with the combined-street rig
        ("V4_blocker", {"RENDER_INTERIOR_BLOCKER": "1"}),  # ① 等价物: window backing
    ]
    paths, labels, table = [], [], {}
    for tag, env in variants:
        print(f"[ab] {tag}: rendering...", flush=True)
        base = "bistro" if tag.startswith("V3s") else "daylight"
        p = console_render(tag, env, use_preset_rig=base)
        paths.append(p)
        labels.append(tag)
        table[tag] = metrics(p)
        print(f"[ab] {tag}: {table[tag]}", flush=True)
    if not SKIP_COMBINED:
        print("[ab] V3_combined: rendering via server...", flush=True)
        p = server_render_combined("V3_combined")
        paths.append(p)
        labels.append("V3_combined (fix-1)")
        table["V3_combined"] = metrics(p)
        print(f"[ab] V3_combined: {table['V3_combined']}", flush=True)

    contact_sheet(paths, labels, os.path.join(OUT, "contact_sheet.png"))
    with open(os.path.join(OUT, "metrics.txt"), "w") as f:
        f.write(f"Q1 blue-window A/B — pose {CAM_POS} fov {CAM_FOV} {W}x{H}@{SPP}\n")
        f.write(f"{'variant':18s} {'bluePx':>7s} {'blueMean':>9s} {'satMean':>8s} "
                f"{'satP90':>7s} {'luma':>6s}  panes RGB / facade RGB\n")
        for tag in table:
            m = table[tag]
            f.write(f"{tag:18s} {m['bluePx']:7d} {m['blueMean']:9.4f} {m['satMean']:8.3f} "
                    f"{m['satP90']:7.3f} {m['lumaMean']:6.3f}  {m['paneRGB']} / {m['facadeRGB']}\n")
        f.write("\nReference (official plate, same crop regions, 480p):\n")
        ref = metrics(os.path.join(REPO, "reference/official_bistro_exterior1_daylight.png"))
        f.write(f"{'official':18s} {ref['bluePx']:7d} {ref['blueMean']:9.4f} {ref['satMean']:8.3f} "
                f"{ref['satP90']:7.3f} {ref['lumaMean']:6.3f}  {ref['paneRGB']} / {ref['facadeRGB']}\n")
    print(open(os.path.join(OUT, "metrics.txt")).read())


if __name__ == "__main__":
    main()