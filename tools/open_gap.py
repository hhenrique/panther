#!/usr/bin/env python3
"""Step 2: cut the false wall out of the gap behind the front leg and stitch new inner walls."""
import argparse
import json
import shutil
from pathlib import Path

import manifold3d as m3
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd, sparse
from scipy.interpolate import PchipInterpolator
from scipy.sparse.linalg import spsolve

from meshlib import (BASE, NORMAL, OCCLUSION, W, adjacency, boundary_loops, load_scan, normals, rasterise,
                     read_image, sample, save_jpeg)

# The white patch's outline, traced by hand on 500 px renders of the ORIGINAL scan.
# View: azimuth, elevation, distance, target (40 degree lens, as in render_views.py).
# Each line runs from the top of the patch down one side.
NEAR_VIEW = (125, 0, .45, (.07, .36, 0))
NEAR_LEG = [(286, 78), (270, 115), (255, 165), (245, 215), (239, 262), (234, 308)]
NEAR_BELLY = [(286, 78), (310, 112), (338, 155), (355, 195), (361, 240), (356, 290), (349, 312)]
FAR_VIEW = (320, -15, .4, (0, .34, 0))
FAR_LEG = [(308, 229), (328, 246), (337, 275), (345, 308)]
FAR_BELLY = [(308, 229), (287, 243), (268, 272), (246, 308)]
FLOOR = .293       # height inside the existing opening where the cutter is closed
SIDE_POINTS = 22   # outline points per side
RINGS = 19         # cross-sections along the tunnel


def segment_hits(origin, direction, V, faces):
    """Moller-Trumbore for one ray against every face: t, u, v, valid."""
    v0, v1, v2 = (V[faces[:, k]] for k in range(3))
    e1, e2 = v1 - v0, v2 - v0
    p = np.cross(direction, e2)
    det = (e1 * p).sum(1)
    ok = abs(det) > 1e-16
    det = np.where(ok, det, 1)
    s = origin - v0
    q = np.cross(s, e1)
    return (e2 * q).sum(1) / det, (s * p).sum(1) / det, (q @ direction) / det, ok


def project(s, view, pixels):
    """Pixels of a render -> points on the scan's surface."""
    az, el, dist, target = view
    a, e = np.radians([az, el])
    f = np.array([np.sin(a) * np.cos(e), np.sin(e), np.cos(a) * np.cos(e)])
    eye = np.array(target) + dist * f
    right = np.cross([0, 1, 0], f)
    right /= np.linalg.norm(right)
    up, k = np.cross(f, right), np.tan(np.radians(20))
    out = []
    for x, y in pixels:
        d = -f + right * (x / 250 - 1) * k + up * (1 - y / 250) * k
        d /= np.linalg.norm(d)
        t, u, v, ok = segment_hits(eye, d, s.Pw, s.Fw)
        out.append(eye + d * t[ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-4)].min())
    return np.array(out)


def outline(leg, belly):
    def resample(p):
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        return PchipInterpolator(t / t[-1], p)(np.linspace(0, 1, SIDE_POINTS))

    o = np.r_[resample(leg)[::-1], resample(belly)[1:]]
    o = np.r_[o[:1], o, o[-1:]]
    o[0, 1] = o[-1, 1] = FLOOR
    mid = (o[0] + o[-1]) / 2
    o[0] += .1 * (mid - o[0])
    o[-1] += .1 * (mid - o[-1])
    return o


def make_cutter(near, far):
    """Closed solid joining the two outlines, reaching slightly past each surface."""
    d = far - near
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    rings = [near - d * .035] + [near + (far - near) * t for t in np.linspace(0, 1, RINGS)] + [far + d * .03]
    V, K, n = np.concatenate(rings), len(near), len(rings)
    tri = []
    for i in range(n - 1):
        for j in range(K):
            a, b = i * K + j, i * K + (j + 1) % K
            tri += [(a, b, b + K), (a, b + K, a + K)]
    for start, flip in ((0, True), ((n - 1) * K, False)):
        i, j = start, start + K - 1
        while j - i > 1:
            tri.append((i, j, i + 1) if flip else (i + 1, j, i))
            i += 1
            if j - i > 1:
                tri.append((i, j, j - 1) if flip else (j - 1, j, i))
                j -= 1
    tri = np.array(tri)
    if (V[tri[:, 0]] * np.cross(V[tri[:, 1]], V[tri[:, 2]])).sum() < 0:
        tri = tri[:, ::-1]
    # UVs from 2 to 3 mark these faces as new walls after the cut
    uv = np.c_[2 + np.tile(np.linspace(0, 1, K), n), 2 + np.repeat(np.linspace(0, 1, n), K)]
    return np.c_[V, uv], tri


def solid(props, tri, merge=None):
    kw = {} if merge is None else dict(merge_from_vert=merge[0].astype("u4"), merge_to_vert=merge[1].astype("u4"))
    m = m3.Manifold(m3.Mesh(vert_properties=props.astype("f4"), tri_verts=tri.astype("u4"), **kw))
    if m.status() != m3.Error.NoError:
        raise SystemExit(f"not a closed solid: {m.status()}")
    return m


def cut(s):
    """Subtract the cutter. Returns vertices (x y z u v), faces, and which faces are new."""
    near = outline(project(s, NEAR_VIEW, NEAR_LEG), project(s, NEAR_VIEW, NEAR_BELLY))
    far = outline(project(s, FAR_VIEW, FAR_LEG), project(s, FAR_VIEW, FAR_BELLY))
    f = s.Fw
    good = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    # the scan is open at its outer edge: close it with temporary faces
    first = np.full(s.nw, -1)
    first[s.inv[::-1]] = np.arange(len(s.P))[::-1]
    centres, caps = [], []
    for loop in boundary_loops(f[good]):
        c = len(s.P) + len(centres)
        centres.append(s.Pw[loop].mean(0))
        caps += [(first[loop[(k + 1) % len(loop)]], first[loop[k]], c) for k in range(len(loop))]
    props = np.r_[np.c_[s.Pw[s.inv], s.UV], np.c_[np.array(centres), np.zeros((len(centres), 2))]]
    src, dst = np.arange(len(s.P)), first[s.inv]
    k = src != dst
    scan = solid(props, np.r_[s.F[good], np.array(caps)], (src[k], dst[k]))
    result = scan - solid(*make_cutter(near, far))
    print("pieces after the cut:", len(result.decompose()))
    g = result.to_mesh()
    v, t = np.array(g.vert_properties), np.array(g.tri_verts).astype(int)
    new = (v[t][:, :, 3] > 1.5).all(1)
    temp = np.zeros(len(v), bool)
    for c in np.array(centres, "f4"):
        temp |= np.abs(v[:, :3] - c).max(1) < 1e-6
    keep = ~temp[t].any(1)
    used, t = np.unique(t[keep], return_inverse=True)
    return v[used].astype(float), t.reshape(-1, 3), new[keep]


def free_square(v, faces):
    """Largest unused square in the texture: x, y, size in pixels."""
    occupied = Image.new("L", (1024, 1024))
    draw = ImageDraw.Draw(occupied)
    for t in v[faces, 3:5] * 1024:
        draw.polygon([tuple(q) for q in t], fill=1, outline=1)
    free = nd.distance_transform_cdt(np.pad(np.asarray(occupied) == 0, 1), "chessboard")[1:-1, 1:-1]
    cy, cx = np.unravel_index(free.argmax(), free.shape)
    r = int(free.max()) - 2
    return (cx - r) * 4, (cy - r) * 4, 8 * r


def count_crossings(Q, fw, edges):
    bad = 0
    for p, q in edges:
        t, u, v, ok = segment_hits(Q[p], Q[q] - Q[p], Q, fw)
        hit = ok & (u > 1e-5) & (v > 1e-5) & (u + v < 1 - 1e-5) & (t > 1e-5) & (t < 1 - 1e-5)
        bad += (hit & ~((fw == p) | (fw == q)).any(1)).any()
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scan", type=Path, help="original glTF folder")
    ap.add_argument("painted", type=Path, help="glTF folder written by repaint.py")
    ap.add_argument("fur", type=Path, help="fur detail written by repaint.py --fur")
    ap.add_argument("out", type=Path, help="output glTF folder")
    args = ap.parse_args()
    s = load_scan(args.scan)
    v, f, new = cut(s)

    # give the new walls their own area in the texture
    x0, y0, size = free_square(v, f[~new])
    wall = np.unique(f[new])
    assert not np.isin(wall, f[~new]).any()
    v[wall, 3] = (x0 + 6 + (v[wall, 3] - 2) * (size - 12)) / W
    v[wall, 4] = (y0 + 6 + (v[wall, 4] - 2) * (size - 12)) / W

    # weld by position, then soften the cut edge and the walls
    wi = np.unique(np.round(v[:, :3] / 2e-6).astype(int), axis=0, return_inverse=True)[1].ravel()
    n = wi.max() + 1
    Q = np.zeros((n, 3))
    Q[wi] = v[:, :3]
    fw = wi[f]
    ok = (fw[:, 0] != fw[:, 1]) & (fw[:, 1] != fw[:, 2]) & (fw[:, 0] != fw[:, 2])
    f, new, fw = f[ok], new[ok], fw[ok]
    e = np.sort(np.concatenate([fw[:, [0, 1]], fw[:, [1, 2]], fw[:, [2, 0]]]), 1)
    edges, uses = np.unique(e, axis=0, return_counts=True)
    A, deg = adjacency(fw, n)
    is_wall, is_old = np.zeros(n, bool), np.zeros(n, bool)
    is_wall[fw[new]] = True
    is_old[fw[~new]] = True
    rim = is_wall & is_old
    w = rim.astype(float)
    for _ in range(4):
        w = np.maximum(w, .72 * np.asarray(A.multiply(w[None, :]).max(1).todense()).ravel())
    w = np.where(is_wall, np.maximum(w, .3), np.where(w > .3, w, 0))
    w[np.unique(edges[uses == 1])] = 0  # never move the scan's open outer edge
    before = Q.copy()
    for _ in range(12):
        Q += .5 * w[:, None] * ((A @ Q) / deg[:, None] - Q)
    moved = np.linalg.norm(Q - before, axis=1) > 0
    v[moved[wi], :3] = Q[wi][moved[wi]]

    # colour the walls from the bronze at the rim, plus fur detail
    tex = read_image(args.painted / BASE)
    old = np.unique(f[~new])
    col, count = np.zeros((n, 3)), np.zeros(n)
    np.add.at(col, wi[old], sample(nd.gaussian_filter(tex, (3, 3, 0)), v[:, 3:5])[old])
    np.add.at(count, wi[old], 1)
    col /= np.maximum(count, 1)[:, None]
    inner = np.where(is_wall & ~rim)[0]
    other = np.where(~(is_wall & ~rim))[0]
    lap = (sparse.diags(deg) - A).tocsr()
    col[inner] = np.exp(spsolve(lap[inner][:, inner].tocsc(),
                                -lap[inner][:, other] @ np.log(col[other].clip(6, 60))))
    N = normals(Q, fw)[0]
    R = rasterise(f, v[:, 3:5], np.where(new)[0], 10)
    X, Y, fi = R[:, :3].astype(int).T
    bc = R[:, 3:6].clip(0, 1)
    bc /= bc.sum(1, keepdims=True)
    k = (X >= x0) & (X < x0 + size) & (Y >= y0) & (Y < y0 + size)
    X, Y, fi, bc = X[k], Y[k], fi[k], bc[k]
    p = (Q[fw[fi]] * bc[..., None]).sum(1)
    blend = np.abs((N[fw[fi]] * bc[..., None]).sum(1)) ** 4
    blend /= blend.sum(1, keepdims=True)
    ratio = np.load(args.fur)

    def detail(a, b):
        return nd.map_coordinates(ratio, [p[:, b] * 3900 + 1650, p[:, a] * 3900 + 1650], order=1, mode="mirror")

    fur = blend[:, 0] * detail(2, 1) + blend[:, 1] * detail(0, 2) + blend[:, 2] * detail(0, 1)
    tex[Y, X] = (col[fw[fi]] * bc[..., None]).sum(1) * fur[:, None]

    # write the textures
    shutil.copytree(args.painted, args.out, dirs_exist_ok=True)
    save_jpeg(tex, args.out / BASE)
    for name, value in ((NORMAL, (128, 128, 255)), (OCCLUSION, 235)):
        im = Image.open(args.scan / name)
        im.load()
        im.paste(value, (x0, y0, x0 + size, y0 + size))
        save_jpeg(im, args.out / name)

    # write the mesh
    if len(v) > 65535:
        raise SystemExit("too many vertices for 16-bit indices")
    pos = v[:, :3].astype("<f4")
    gltf, blob = s.gltf, b""
    for view, data in zip(gltf["bufferViews"], (f.astype("<u2"), pos, v[:, 3:5].astype("<f4"))):
        blob += b"\0" * (-len(blob) % 4)
        view["byteOffset"], view["byteLength"] = len(blob), data.nbytes
        blob += data.tobytes()
    indices, position, uv = gltf["accessors"]
    indices["count"] = f.size
    position.update(count=len(v), min=pos.min(0).tolist(), max=pos.max(0).tolist())
    uv["count"] = len(v)
    gltf["buffers"][0]["byteLength"] = len(blob)
    (args.out / "poly_geometry.bin").write_bytes(blob)
    (args.out / "poly.gltf").write_text(json.dumps(gltf, indent=1))
    print(f"{len(f)} triangles, {len(v)} vertices, {new.sum()} new wall faces -> {args.out}")

    # checks
    changed = is_wall | moved
    print("open edges:", (uses == 1).sum(), " edges shared by more than two faces:", (uses > 2).sum())
    print("self-intersecting edges near the cut:", count_crossings(Q, fw, edges[changed[edges].any(1)]))


if __name__ == "__main__":
    main()
