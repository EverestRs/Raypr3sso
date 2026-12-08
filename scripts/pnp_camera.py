#!/usr/bin/env python3
"""Offline PnP camera resection for the Bistro official plate.

Given an official plate, a render made with a known camera, and the FBX, the
tool matches features, ray-casts the render keypoints into the scene to obtain
world-space 3D points, then solves for the official camera.

The official ORCA plate has no camera metadata and the rig is known to be only
approximate.  We solve position + view direction + vertical FOV under a
world-up (no-roll) constraint, which is what the plate's vertical architecture
supports and which removes the planar-correspondence ambiguity.

Pipeline:
  1. load/cache BistroExterior.fbx with Assimp (PreTransformVertices),
  2. SIFT matches official -> current render (mutual + MAGSAC),
  3. ray-cast render keypoints with the current camera -> 3D scene points,
  4. focal sweep PnP for a seed, then robust no-roll least squares,
  5. write pose JSON, renderer camera lines, matched points, and the
     wireframe-on-official acceptance overlay (before/after).

Dependencies (see scripts/requirements-pnp.txt):
  numpy scipy opencv-python-headless pyassimp
pyassimp needs the system Assimp library (libassimp-dev).

Example:
  PYTHONPATH=/tmp/pnp-py python3 scripts/pnp_camera.py \
    --official reference/official_bistro_exterior1_daylight.png \
    --render output_gpu/official_match_uvfix/render_20261125_154301.png \
    --out output_pnp

The current camera defaults to the daylight preset / official-match script:
  position (-23.011794, 6.429860, -0.190645),
  direction (0.965115, -0.260518, 0.026140), up Y, fov 37.8505.
"""

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None
try:
    from scipy.optimize import least_squares
except ImportError:  # pragma: no cover
    least_squares = None

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = ROOT / "models/Bistro_v5_2/BistroExterior.fbx"
DEFAULT_OFFICIAL = ROOT / "reference/official_bistro_exterior1_daylight.png"
DEFAULT_CURRENT = [-23.011794, 6.429860, -0.190645,
                   0.965115, -0.260518, 0.026140,
                   0.0, 1.0, 0.0, 37.8505]


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def unit(v):
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def make_camera(position, direction, up, fov):
    w = unit(direction)
    up = unit(up)
    right = unit(np.cross(w, up))
    v = np.cross(right, w)
    return {
        "position": np.asarray(position, dtype=np.float64),
        "direction": w,
        "up": up,
        "right": right,
        "v": v,
        "fov": float(fov),
    }


def params_to_camera(p, up):
    yaw, pitch = p[3], p[4]
    direction = np.array([
        math.cos(pitch) * math.cos(yaw),
        math.sin(pitch),
        math.cos(pitch) * math.sin(yaw),
    ])
    return make_camera(p[:3], direction, up, p[5])


def camera_rays(cam, pixels, width, height):
    aspect = width / height
    tan_fov = math.tan(math.radians(cam["fov"]) / 2.0)
    px = pixels[:, 0] + 0.5
    py = pixels[:, 1] + 0.5
    ndc_x = (2.0 * px / width - 1.0) * aspect * tan_fov
    ndc_y = (1.0 - 2.0 * py / height) * tan_fov
    dirs = (ndc_x[:, None] * cam["right"] +
            ndc_y[:, None] * cam["v"] +
            cam["direction"])
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    return dirs


def project(cam, points, width, height):
    aspect = width / height
    tan_fov = math.tan(math.radians(cam["fov"]) / 2.0)
    d = points - cam["position"]
    z = d @ cam["direction"]
    q = np.full((len(points), 2), np.nan, dtype=np.float64)
    ok = z > 1e-4
    if np.any(ok):
        x = (d[ok] @ cam["right"]) / z[ok]
        y = (d[ok] @ cam["v"]) / z[ok]
        q[ok, 0] = (x / (aspect * tan_fov) + 1.0) * width / 2.0 - 0.5
        q[ok, 1] = (1.0 - y / tan_fov) * height / 2.0 - 0.5
    return q, z


def parse_camera(values):
    pos = np.array(values[0:3], dtype=np.float64)
    direction = np.array(values[3:6], dtype=np.float64)
    up = np.array(values[6:9], dtype=np.float64)
    fov = float(values[9])
    if np.linalg.norm(direction) < 1e-9 or np.linalg.norm(up) < 1e-9:
        die("--current direction/up must be non-zero")
    return make_camera(pos, direction, up, fov)


def load_mesh_cache(path, names_path, model, rebuild):
    if path.exists() and names_path.exists() and not rebuild:
        d = np.load(path, mmap_mode="r")
        tris = np.asarray(d["tris"])
        mids = np.asarray(d["mids"])
        bounds = np.asarray(d["bounds"])
        names = json.loads(names_path.read_text())
        return tris, mids, bounds, names

    try:
        import pyassimp
        from pyassimp import postprocess as pp
    except ImportError:
        die("pyassimp is required to build the mesh cache "
            "(pip install pyassimp; needs system libassimp)")

    if not model.exists():
        die(f"model not found: {model}")
    print(f"building mesh cache from {model} (first run only)...", flush=True)
    t0 = time.time()
    # Same import flags as src/model.cpp, so vertices are pre-transformed world
    # space and match the renderer's coordinates exactly.
    flags = (pp.aiProcess_Triangulate |
             pp.aiProcess_PreTransformVertices |
             pp.aiProcess_OptimizeMeshes |
             pp.aiProcess_FixInfacingNormals)
    tri_chunks, id_chunks = [], []
    names, bounds, starts, counts = [], [], [], []
    ntri = 0
    with pyassimp.load(str(model), processing=flags) as scene:
        for mesh in scene.meshes:
            verts = np.asarray(mesh.vertices, dtype=np.float32).reshape(-1, 3)
            faces = np.asarray(mesh.faces, dtype=np.int32).reshape(-1, 3)
            if not len(verts) or not len(faces):
                continue
            mesh_id = len(names)
            names.append(mesh.name)
            bounds.append(np.r_[verts.min(0), verts.max(0)])
            starts.append(ntri)
            counts.append(len(faces))
            ntri += len(faces)
            tri_chunks.append(verts[faces])
            id_chunks.append(np.full(len(faces), mesh_id, dtype=np.int32))
    if not tri_chunks:
        die("no triangles imported from FBX")
    tris = np.concatenate(tri_chunks)
    mids = np.concatenate(id_chunks)
    bounds = np.asarray(bounds, dtype=np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, tris=tris, mids=mids, bounds=bounds,
             starts=np.asarray(starts), counts=np.asarray(counts))
    names_path.write_text(json.dumps(names, ensure_ascii=False, indent=0))
    print(f"  {len(names)} meshes, {len(tris)} triangles, "
          f"{time.time() - t0:.1f}s", flush=True)
    return tris, mids, bounds, names


def select_candidates(tris, cam, max_dist, margin=1.45):
    cen = (tris[:, 0, :] + tris[:, 1, :] + tris[:, 2, :]) / 3.0
    rel = cen - cam["position"]
    depth = rel @ cam["direction"]
    tan_fov = math.tan(math.radians(cam["fov"]) / 2.0) * margin
    side = np.abs(rel @ cam["right"]) / np.maximum(depth, 0.05)
    upv = np.abs(rel @ cam["v"]) / np.maximum(depth, 0.05)
    # The horizontal bound is aspect*t; use a generous 2.5 so the candidate
    # set does not depend on the render aspect here.
    ok = ((depth > 0.05) & (depth < max_dist) &
          (side < 2.5 * tan_fov) & (upv < tan_fov))
    return ok


def raycast(origin, dirs, tris, max_dist):
    n = len(dirs)
    best_t = np.full(n, np.inf, dtype=np.float32)
    best_pt = np.full((n, 3), np.nan, dtype=np.float32)
    origin = np.asarray(origin, dtype=np.float32)
    dirs = np.asarray(dirs, dtype=np.float32)
    d3 = dirs[:, None, :]
    # Cap n*chunk at ~3.5M triangle-ray tests to bound temporaries.
    chunk = max(4096, min(60000, int(3_500_000 / max(n, 1))))
    t0 = time.time()
    for start in range(0, len(tris), chunk):
        tr = tris[start:start + chunk]
        v0 = tr[:, 0]
        e1 = tr[:, 1] - v0
        e2 = tr[:, 2] - v0
        pv = np.cross(d3, np.broadcast_to(e2[None, :, :], (n, len(tr), 3)))
        det = np.sum(pv * e1[None, :, :], axis=2)
        ok = np.abs(det) > 1e-7
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0).astype(np.float32)
        tv = np.broadcast_to(origin[None, None, :] - v0[None, :, :],
                             (n, len(tr), 3))
        u = np.sum(tv * pv, axis=2) * inv
        qv = np.cross(tv, np.broadcast_to(e1[None, :, :], tv.shape))
        v = np.sum(d3 * qv, axis=2) * inv
        t = np.sum(np.broadcast_to(e2[None, :, :], tv.shape) * qv, axis=2) * inv
        hit = ok & (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0) & (t > 1e-4)
        t = np.where(hit, t, np.inf)
        k = np.argmin(t, axis=1)
        tk = t[np.arange(n), k]
        upd = tk < best_t
        best_t[upd] = tk[upd]
        best_pt[upd] = origin + dirs[upd] * tk[upd, None]
    best_pt[~np.isfinite(best_t) | (best_t > max_dist)] = np.nan
    best_t[~np.isfinite(best_t) | (best_t > max_dist)] = np.inf
    print(f"  ray-cast {len(tris)} tris x {n} rays in {time.time() - t0:.1f}s")
    return best_pt, best_t


def dedupe_matches(p1, p2, radius=1.5):
    keep = []
    for i in range(len(p1)):
        dup = False
        for j in keep:
            if (np.linalg.norm(p1[i] - p1[j]) < radius and
                    np.linalg.norm(p2[i] - p2[j]) < radius):
                dup = True
                break
        if not dup:
            keep.append(i)
    return np.asarray(keep, dtype=np.int32)


def match_images(official, render, args):
    g1 = cv2.cvtColor(official, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(render, cv2.COLOR_BGR2GRAY)
    if args.clahe > 0:
        clahe = cv2.createCLAHE(clipLimit=args.clahe, tileGridSize=(8, 8))
        g1, g2 = clahe.apply(g1), clahe.apply(g2)
    sift = cv2.SIFT_create(nfeatures=args.nfeatures,
                           contrastThreshold=args.contrast,
                           edgeThreshold=12)
    k1, d1 = sift.detectAndCompute(g1, None)
    k2, d2 = sift.detectAndCompute(g2, None)
    if d1 is None or d2 is None or len(k1) < 8 or len(k2) < 8:
        die("SIFT found too few features")
    bf = cv2.BFMatcher(cv2.NORM_L2)
    m12 = bf.knnMatch(d1, d2, k=2)
    m21 = bf.knnMatch(d2, d1, k=2)
    g12 = {m.queryIdx: m.trainIdx for m, n in m12
           if m.distance < args.ratio * n.distance}
    g21 = {m.queryIdx: m.trainIdx for m, n in m21
           if m.distance < args.ratio * n.distance}
    mutual = [(i, j) for i, j in g12.items() if g21.get(j) == i]
    if len(mutual) < 8:
        die(f"too few mutual SIFT matches ({len(mutual)})")
    p1 = np.float32([k1[i].pt for i, _ in mutual])
    p2 = np.float32([k2[j].pt for _, j in mutual])
    keep = dedupe_matches(p1, p2)
    p1, p2 = p1[keep], p2[keep]

    mask = None
    fm_type = getattr(cv2, "USAC_MAGSAC", None)
    try:
        if fm_type is not None:
            _, mask = cv2.findFundamentalMat(
                p1, p2, fm_type, args.ransac_px, 0.999, 200000)
    except cv2.error:
        mask = None
    if mask is None or int(mask.sum()) < 8:
        _, mask = cv2.findFundamentalMat(
            p1, p2, cv2.FM_RANSAC, args.ransac_px, 0.999, 200000)
    if mask is not None and int(mask.sum()) >= 8:
        m = mask.ravel() > 0
        n_before = len(p1)
        p1, p2 = p1[m], p2[m]
    else:
        n_before = len(p1)
    print(f"  SIFT mutual {len(mutual)}, dedup {n_before}, "
          f"geometric inliers {len(p1)}")
    return p1, p2


def parse_labels(path):
    data = json.loads(Path(path).read_text())
    if not isinstance(data, list):
        die("--labels must be a JSON list")
    official, render = [], []
    for i, item in enumerate(data):
        try:
            official.append(item["official"])
            render.append(item["render"])
        except (KeyError, TypeError):
            die(f"label {i} needs 'official' and 'render' [x, y]")
    return np.float32(official), np.float32(render)


def solve_seed(obj, img, width, height, args):
    flags = []
    for name in ("SOLVEPNP_SQPNP", "SOLVEPNP_EPNP", "SOLVEPNP_ITERATIVE"):
        if hasattr(cv2, name):
            flags.append(getattr(cv2, name))
    if not flags:
        flags = [cv2.SOLVEPNP_ITERATIVE]
    best = None
    fovs = np.arange(args.fov_min, args.fov_max + 1e-9, args.fov_step)
    for fov in fovs:
        f = height / (2.0 * math.tan(math.radians(float(fov)) / 2.0))
        K = np.array([[f, 0.0, (width - 1) / 2.0],
                      [0.0, f, (height - 1) / 2.0],
                      [0.0, 0.0, 1.0]])
        for flag in flags:
            try:
                ok, rvec, tvec, inliers = cv2.solvePnPRansac(
                    obj, img, K, None,
                    reprojectionError=args.ransac_px,
                    iterationsCount=20000,
                    confidence=0.9999,
                    flags=flag)
            except cv2.error:
                continue
            if not ok or inliers is None or len(inliers) < 6:
                continue
            proj, _ = cv2.projectPoints(obj, rvec, tvec, K, None)
            err = np.linalg.norm(proj.reshape(-1, 2) - img, axis=1)
            ii = inliers.ravel()
            med = float(np.median(err[ii]))
            # Consensus first; a low-median subset of a few points is a
            # classic planar-PnP degeneracy, not a better seed.
            score = (-len(ii), med)
            if best is None or score < best["score"]:
                R, _ = cv2.Rodrigues(rvec)
                best = {
                    "score": score,
                    "fov": float(fov),
                    "f": f,
                    "rvec": rvec,
                    "tvec": tvec,
                    "inliers": len(ii),
                    "median": med,
                    "position": (-R.T @ tvec).ravel(),
                    "direction": (R.T @ np.array([0.0, 0.0, 1.0])).ravel(),
                }
    if best is None:
        die("unconstrained PnP seed failed; increase matches or widen FOV range")
    print(f"  focal sweep seed: fov {best['fov']:.1f} deg, "
          f"{best['inliers']}/{len(obj)} inliers, seed median "
          f"{best['median']:.2f}px")
    return best


def np_residuals(p, up, X, Y, width, height):
    cam = params_to_camera(p, up)
    q, _ = project(cam, X, width, height)
    r = q - Y
    r[~np.isfinite(r)] = 1e4
    return r.ravel()


def fit_no_roll(obj, img, seed, current, obj_all, img_all, args, width, height):
    up = current["up"]
    yaw = math.atan2(float(seed["direction"][2]), float(seed["direction"][0]))
    pitch = math.asin(float(np.clip(seed["direction"][1], -1.0, 1.0)))
    pos = np.asarray(seed["position"], dtype=np.float64)
    starts = [np.r_[pos, yaw, pitch, seed["fov"]]]
    starts.append(np.r_[pos, yaw, pitch, 38.0])
    starts.append(np.r_[pos, yaw, pitch, 42.0])
    cdir = current["direction"]
    starts.append(np.r_[
        current["position"],
        math.atan2(cdir[2], cdir[0]),
        math.asin(float(np.clip(cdir[1], -1.0, 1.0))),
        current["fov"],
    ])
    lb = [-200.0, -20.0, -200.0, -math.pi, -1.45, 10.0]
    ub = [200.0, 60.0, 200.0, math.pi, 1.45, 85.0]
    is_planar = False
    min_keep = max(8, int(0.25 * len(obj)))
    prev_mask = None
    fit_X, fit_Y = obj, img
    best = None
    for iteration in range(4):
        cand = []
        for start in starts:
            try:
                res = least_squares(
                    lambda p: np_residuals(p, up, fit_X, fit_Y, width, height),
                    start, loss="soft_l1", f_scale=1.5,
                    bounds=(lb, ub), max_nfev=4000)
            except Exception:
                continue
            cam = params_to_camera(res.x, up)
            q_all, _ = project(cam, obj_all, width, height)
            errs = np.linalg.norm(q_all - img_all, axis=1)
            mask = np.isfinite(errs) & (errs <= args.inlier_px)
            if int(mask.sum()) < min_keep:
                continue
            med = float(np.median(errs[mask]))
            # Consensus first, then residual. Trimming by a low median alone
            # can collapse onto a small planar subset.
            cand.append((int(mask.sum()), med, res.x, mask, errs))
        if not cand:
            die("no-roll optimisation found no valid inlier set")
        cand.sort(key=lambda c: (-c[0], c[1]))
        count, med, p, mask, errs = cand[0]
        if best is None or (-count, med) < (-best[0], best[1]):
            best = (count, med, p, mask, errs)
        print(f"  no-roll iter {iteration}: {count}/{len(obj_all)} "
              f"inliers, median {med:.2f}px")
        if prev_mask is not None and np.array_equal(mask, prev_mask):
            break
        prev_mask = mask
        fit_X, fit_Y = obj_all[mask], img_all[mask]
        starts = [p]

    count, med, p, mask, errs = best
    # A final unweighted fit on the trimmed set removes the soft-L1 bias.
    try:
        res = least_squares(
            lambda q: np_residuals(q, up, obj_all[mask], img_all[mask],
                                   width, height),
            p, loss="linear", bounds=(lb, ub), max_nfev=2000)
        cam = params_to_camera(res.x, up)
        errs2 = np.linalg.norm(project(cam, obj_all, width, height)[0] - img_all,
                              axis=1)
        mask2 = np.isfinite(errs2) & (errs2 <= args.inlier_px)
        old_med = float(np.median(errs[mask])) if mask.sum() else float("inf")
        new_med = float(np.median(errs2[mask2])) if mask2.sum() else float("inf")
        if (int(mask2.sum()) > int(mask.sum()) or
                (int(mask2.sum()) == int(mask.sum()) and new_med <= old_med)):
            p, mask, errs = res.x, mask2, errs2
    except Exception:
        pass
    return p, mask, errs


def save_correspondences(path, obj, img, render, errs, mask, proj,
                         hit_dist):
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["index", "official_x", "official_y", "render_x", "render_y",
                    "X", "Y", "Z", "hit_dist", "reproj_x", "reproj_y",
                    "error_px", "inlier"])
        for i in range(len(obj)):
            w.writerow([i, f"{img[i, 0]:.3f}", f"{img[i, 1]:.3f}",
                        f"{render[i, 0]:.3f}", f"{render[i, 1]:.3f}",
                        f"{obj[i, 0]:.5f}", f"{obj[i, 1]:.5f}",
                        f"{obj[i, 2]:.5f}",
                        f"{hit_dist[i]:.3f}",
                        f"{proj[i, 0]:.3f}" if np.isfinite(proj[i, 0]) else "",
                        f"{proj[i, 1]:.3f}" if np.isfinite(proj[i, 1]) else "",
                        f"{errs[i]:.4f}", int(mask[i])])


def draw_wireframe(base, tris, cam, focus_lo, focus_hi, args, rng):
    img = base.copy()
    cen = (tris[:, 0, :] + tris[:, 1, :] + tris[:, 2, :]) / 3.0
    inside = ((cen[:, 0] > focus_lo[0]) & (cen[:, 0] < focus_hi[0]) &
              (cen[:, 1] > focus_lo[1]) & (cen[:, 1] < focus_hi[1]) &
              (cen[:, 2] > focus_lo[2]) & (cen[:, 2] < focus_hi[2]))
    idx = np.where(inside)[0]
    if not len(idx):
        return img
    if len(idx) > args.overlay_edges:
        idx = rng.choice(idx, size=args.overlay_edges, replace=False)
    tri = tris[idx]
    edges = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]],
                           axis=0)
    pts = edges.reshape(-1, 3)
    q, z = project(cam, pts, base.shape[1], base.shape[0])
    q = q.reshape(-1, 2, 2)
    z = z.reshape(-1, 2)
    h, w = base.shape[:2]
    for (a, b), zz in zip(q, z):
        if not (np.isfinite(a).all() and np.isfinite(b).all()):
            continue
        dep = float(np.mean(zz))
        if dep <= 0.05 or dep > args.max_hit_dist:
            continue
        t = min(1.0, max(0.0, (dep - 4.0) / 55.0))
        color = (int(255 * t), int(255 - 110 * t), int(255 * (1.0 - t)))
        pa = tuple(np.round(a).astype(int))
        pb = tuple(np.round(b).astype(int))
        if max(abs(pa[0]), abs(pa[1]), abs(pb[0]), abs(pb[1])) > 20000:
            continue
        cv2.line(img, pa, pb, color, 1, cv2.LINE_AA)
    return img


def add_legend(img, lines, origin=(18, 20)):
    x, y = origin
    pad = 8
    sizes = [cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, 0.52, 1)[0]
             for t in lines]
    bw = max(s[0] for s in sizes) + 2 * pad
    bh = sum(s[1] + 7 for s in sizes) + 2 * pad
    overlay = img.copy()
    cv2.rectangle(overlay, (x - pad, y - pad),
                  (x - pad + bw, y - pad + bh), (0, 0, 0), -1)
    img[:] = cv2.addWeighted(overlay, 0.62, img, 0.38, 0)
    yy = y
    for t, s in zip(lines, sizes):
        cv2.putText(img, t, (x, yy + s[1]), cv2.FONT_HERSHEY_SIMPLEX,
                    0.52, (255, 255, 255), 1, cv2.LINE_AA)
        yy += s[1] + 7


def draw_points(img, cam, obj, errs, mask, width, height):
    q, _ = project(cam, obj, width, height)
    for i in range(len(obj)):
        if not np.isfinite(q[i]).all():
            continue
        p = tuple(np.round(q[i]).astype(int))
        if not (-50 < p[0] < width + 50 and -50 < p[1] < height + 50):
            continue
        ok = bool(mask[i])
        color = (60, 230, 60) if ok else (40, 40, 255)
        cv2.circle(img, p, 6, color, 2, cv2.LINE_AA)
        if ok and errs[i] <= 4.0:
            label = f"{errs[i]:.1f}"
        elif errs[i] < 100.0:
            label = f"{errs[i]:.0f}"
        else:
            label = "X"
        cv2.putText(img, label, (p[0] + 8, p[1] - 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)


def make_overlays(args, official, tris, current, solved_cam, obj,
                  errs, mask, pose, width, height):
    inl_pts = obj[mask]
    if len(inl_pts):
        lo = inl_pts.min(0) - np.array([10.0, 2.0, 10.0])
        hi = inl_pts.max(0) + np.array([10.0, 12.0, 10.0])
    else:
        lo = np.array([-30.0, -1.0, -30.0])
        hi = np.array([30.0, 20.0, 30.0])

    before = draw_wireframe(official, tris, current, lo, hi, args,
                            np.random.default_rng(args.seed))
    add_legend(before, ["BEFORE  current rig",
                        f"pos {current['position'][0]:.1f},"
                        f"{current['position'][1]:.1f},"
                        f"{current['position'][2]:.1f}  "
                        f"fov {current['fov']:.1f}"])
    solved = draw_wireframe(official, tris, solved_cam, lo, hi, args,
                            np.random.default_rng(args.seed))
    draw_points(solved, solved_cam, obj, errs, mask, width, height)
    n_in = int(mask.sum())
    med = float(np.median(errs[mask])) if n_in else float("nan")
    add_legend(solved, [
        f"PNP SOLVED  {n_in}/{len(obj)} inliers  median {med:.2f}px",
        f"pos {pose[0]:.3f}, {pose[1]:.3f}, {pose[2]:.3f}   "
        f"fov {pose[5]:.3f} deg",
        "green=inlier  red=outlier   yellow near -> blue far",
    ])
    cv2.imwrite(str(args.out / "overlay_before.png"), before)
    cv2.imwrite(str(args.out / "overlay_solved.png"), solved)
    clean = draw_wireframe(official, tris, solved_cam, lo, hi, args,
                           np.random.default_rng(args.seed))
    cv2.imwrite(str(args.out / "overlay_solved_clean.png"), clean)

    hw = width // 2
    hh = height // 2
    pair = np.hstack([cv2.resize(before, (hw, hh)),
                      cv2.resize(solved, (hw, hh))])
    cv2.imwrite(str(args.out / "overlay_before_after.png"), pair)


def main():
    ap = argparse.ArgumentParser(
        description="Offline PnP resection of the Bistro official plate",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Pipeline:", 1)[0].strip())
    ap.add_argument("--official", type=Path, default=DEFAULT_OFFICIAL)
    ap.add_argument("--render", type=Path, required=True,
                    help="render made with the known current camera")
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--out", type=Path, default=ROOT / "output_pnp")
    ap.add_argument("--cache", type=Path, default=None,
                    help="mesh cache (default: <out>/cache/bistro_exterior.npz)")
    ap.add_argument("--rebuild-cache", action="store_true")
    ap.add_argument("--current", nargs=10, type=float, default=DEFAULT_CURRENT,
                    metavar=("PX", "PY", "PZ", "DX", "DY", "DZ",
                             "UX", "UY", "UZ", "FOV"))
    ap.add_argument("--labels", type=Path, default=None,
                    help="optional JSON list of {name, official:[x,y], render:[x,y]}")
    ap.add_argument("--ratio", type=float, default=0.80)
    ap.add_argument("--nfeatures", type=int, default=30000)
    ap.add_argument("--contrast", type=float, default=0.006)
    ap.add_argument("--clahe", type=float, default=2.0)
    ap.add_argument("--ransac-px", type=float, default=3.0)
    ap.add_argument("--inlier-px", type=float, default=4.0)
    ap.add_argument("--fov-min", type=float, default=30.0)
    ap.add_argument("--fov-max", type=float, default=56.0)
    ap.add_argument("--fov-step", type=float, default=0.5)
    ap.add_argument("--max-hit-dist", type=float, default=120.0)
    ap.add_argument("--overlay-edges", type=int, default=9000)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--roll-fallback", dest="roll_fallback",
                    action="store_true", default=True,
                    help="use the 6-DOF seed pose if the no-roll fit fails")
    ap.add_argument("--no-roll-fallback", dest="roll_fallback",
                    action="store_false")
    args = ap.parse_args()

    if cv2 is None or least_squares is None:
        die("missing Python deps; see scripts/requirements-pnp.txt")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "cache").mkdir(exist_ok=True)
    if args.cache is None:
        args.cache = args.out / "cache/bistro_exterior.npz"
    cache_names = args.cache.with_suffix(".names.json")

    official = cv2.imread(str(args.official), cv2.IMREAD_COLOR)
    render = cv2.imread(str(args.render), cv2.IMREAD_COLOR)
    if official is None:
        die(f"cannot read official image: {args.official}")
    if render is None:
        die(f"cannot read render: {args.render}")
    if official.shape[:2] != render.shape[:2]:
        die(f"official/render sizes differ: {official.shape[1]}x"
            f"{official.shape[0]} vs {render.shape[1]}x{render.shape[0]}; "
            "match the render resolution first")
    height, width = official.shape[:2]
    current = parse_camera(args.current)
    if args.labels:
        print(f"using manual labels: {args.labels}")
        p_off, p_ren = parse_labels(args.labels)
    else:
        print("matching features...")
        p_off, p_ren = match_images(official, render, args)

    print("loading mesh...")
    tris, mids, bounds, names = load_mesh_cache(
        args.cache, cache_names, args.model, args.rebuild_cache)
    cand = select_candidates(tris, current, args.max_hit_dist)
    tris_cand = tris[cand].astype(np.float32)
    print(f"  candidate triangles {len(tris_cand)} / {len(tris)}")

    print("ray-casting correspondences...")
    dirs = camera_rays(current, p_ren, width, height)
    hit_pt, hit_dist = raycast(current["position"], dirs, tris_cand,
                               args.max_hit_dist)
    valid = np.isfinite(hit_dist)
    if int(valid.sum()) < 8:
        die(f"only {int(valid.sum())} ray hits; check current camera/render")
    obj = hit_pt[valid].astype(np.float64)
    img_pts = p_off[valid].astype(np.float64)
    render_pts = p_ren[valid].astype(np.float32)
    hit_dist = hit_dist[valid]
    print(f"  3D correspondences {len(obj)}")

    print("solving pose...")
    seed = solve_seed(obj, img_pts, width, height, args)
    roll_used = False
    try:
        pose, mask, errs = fit_no_roll(obj, img_pts, seed, current, obj, img_pts,
                                       args, width, height)
        solved_cam = params_to_camera(pose, current["up"])
    except SystemExit:
        # The no-roll (world-up) model found no consensus set, but the
        # unconstrained seed has good consensus: keep its roll. Plates
        # rendered with a tilted viewer up-vector need this fallback.
        if not args.roll_fallback:
            raise
        R, _ = cv2.Rodrigues(seed["rvec"])
        upv = -R[1, :]
        solved_cam = make_camera(seed["position"], seed["direction"], upv,
                                 seed["fov"])
        proj_s, _ = project(solved_cam, obj, width, height)
        errs = np.linalg.norm(proj_s - img_pts, axis=1)
        mask = np.isfinite(errs) & (errs <= args.inlier_px)
        yaw = math.atan2(float(solved_cam["direction"][2]),
                         float(solved_cam["direction"][0]))
        pitch = math.asin(float(np.clip(solved_cam["direction"][1], -1.0, 1.0)))
        pose = np.r_[solved_cam["position"], yaw, pitch, seed["fov"]]
        roll_used = True
        print(f"  no-roll fit failed; using full 6-DOF seed with roll "
              f"({int(mask.sum())}/{len(obj)} inliers within "
              f"{args.inlier_px}px)")
    proj, _ = project(solved_cam, obj, width, height)
    n_in = int(mask.sum())
    med = float(np.median(errs[mask])) if n_in else float("nan")
    p90 = float(np.percentile(errs[mask], 90)) if n_in else float("nan")
    print(f"  final: {n_in}/{len(obj)} inliers, median {med:.3f}px, "
          f"p90 {p90:.3f}px")
    print(f"  camera position  {pose[0]:.6f} {pose[1]:.6f} {pose[2]:.6f}")
    print(f"  camera direction "
          f"{solved_cam['direction'][0]:.6f} "
          f"{solved_cam['direction'][1]:.6f} "
          f"{solved_cam['direction'][2]:.6f}")
    print(f"  camera fov       {pose[5]:.4f}")

    save_correspondences(args.out / "correspondences.csv", obj, img_pts,
                         render_pts, errs, mask, proj, hit_dist)

    f_px = height / (2.0 * math.tan(math.radians(pose[5]) / 2.0))
    cur_dir_angle = math.degrees(math.acos(float(np.clip(
        np.dot(solved_cam["direction"], current["direction"]), -1.0, 1.0))))
    pose_json = {
        "camera": {
            "position": [float(x) for x in solved_cam["position"]],
            "direction": [float(x) for x in solved_cam["direction"]],
            "up": [float(x) for x in solved_cam["up"]],
            "fov_deg": float(pose[5]),
            "f_px": f_px,
            "cx_px": (width - 1) / 2.0,
            "cy_px": (height - 1) / 2.0,
        },
        "image": {"width": width, "height": height},
        "solve": {
            "model": "pinhole, square pixels, full 6-DOF (roll kept)" if roll_used
                   else "pinhole, square pixels, world-up (no roll)",
            "correspondences": len(obj),
            "inliers": n_in,
            "inlier_ratio": n_in / max(len(obj), 1),
            "median_px": med,
            "p90_px": p90,
            "threshold_px": args.inlier_px,
            "seed_fov_deg": seed["fov"],
        },
        "current": {
            "position": [float(x) for x in current["position"]],
            "direction": [float(x) for x in current["direction"]],
            "up": [float(x) for x in solved_cam["up"]],
            "fov_deg": current["fov"],
        },
        "delta": {
            "position_m": float(np.linalg.norm(
                solved_cam["position"] - current["position"])),
            "direction_deg": cur_dir_angle,
            "fov_deg": float(pose[5] - current["fov"]),
        },
        "inputs": {
            "official": str(args.official),
            "render": str(args.render),
            "model": str(args.model),
        },
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (args.out / "pose.json").write_text(json.dumps(pose_json, indent=2))
    (args.out / "solved_camera.txt").write_text(
        "# PnP resection (" + ("full 6-DOF, roll kept" if roll_used
                               else "world-up / no-roll") + ")\n"
        f"# {n_in}/{len(obj)} inliers, median {med:.3f}px, p90 {p90:.3f}px\n"
        f"camera position {pose[0]:.6f} {pose[1]:.6f} {pose[2]:.6f}\n"
        f"camera direction {solved_cam['direction'][0]:.6f} "
        f"{solved_cam['direction'][1]:.6f} "
        f"{solved_cam['direction'][2]:.6f}\n"
        f"camera up {solved_cam['up'][0]:.6f} "
        f"{solved_cam['up'][1]:.6f} {solved_cam['up'][2]:.6f}\n"
        f"camera fov {pose[5]:.4f}\n"
        "# create-args prompt values:\n"
        f"{pose[0]:.6f} {pose[1]:.6f} {pose[2]:.6f}\n"
        f"{solved_cam['direction'][0]:.6f} "
        f"{solved_cam['direction'][1]:.6f} "
        f"{solved_cam['direction'][2]:.6f}\n"
        f"{pose[5]:.4f}\n")

    print("rendering wireframe overlays...")
    make_overlays(args, official, tris, current, solved_cam, obj,
                  errs, mask, pose, width, height)

    accepted = n_in >= 16 and med <= 2.0
    print(f"\n{'ACCEPT' if accepted else 'LOW CONFIDENCE'}: "
          f"{n_in}/{len(obj)} inliers, median {med:.3f}px")
    print(f"pose: {args.out / 'pose.json'}")
    print(f"camera: {args.out / 'solved_camera.txt'}")
    print(f"overlay: {args.out / 'overlay_before_after.png'}")


if __name__ == "__main__":
    main()