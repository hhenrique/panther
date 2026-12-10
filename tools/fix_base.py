#!/usr/bin/env python3
"""Step 3: rebuild the marble block and the back edge of the bronze plate.

Works in a frame aligned with the block: u points out of the front (paws) side, w out of the
missing back side, y up. All sizes were measured on this scan, in file units.
"""
import argparse
import json
import shutil
from pathlib import Path

import manifold3d as m3
import numpy as np
from PIL import Image
from scipy import ndimage as nd

from meshlib import boundary_loops, load_scan, normals, sample, save_jpeg
from open_gap import segment_hits, solid

BLOCK_U, BLOCK_W = (-.364, .303), (-.263, .278)    # marble block
PLATE_U, PLATE_W = (-.3405, .279), (-.2515, .268)  # bronze plate
TRIM_U, TRIM_W = (-.3405, .2885), -.2565            # scan kept inside this, at plate height
CUT_W = .235                                       # the plate is rebuilt behind this line
SINK = .0008                                       # overlap that lets the parts fuse
PLATE_DROP = .022                                  # plate thickness
BEVEL = .0035
TEXTURE = "textures/base_colour.jpg"
ATLAS_W, ATLAS_H = 4096, 2048
PX = 3000                                          # texture pixels per unit

_a = np.radians(40)
AXIS_U = np.array([np.sin(_a), 0, np.cos(_a)])
AXIS_W = np.array([np.cos(_a), 0, -np.sin(_a)])


def world(p):
    p = np.asarray(p, float)
    return p[..., :1] * AXIS_U + p[..., 1:2] * np.array([0, 1, 0]) + p[..., 2:] * AXIS_W


def local(V):
    return np.stack([V @ AXIS_U, V[..., 1], V @ AXIS_W], -1)


def height(normal, offset):
    """Height of a fitted plane as a function of u and w."""
    nu, nw = normal @ AXIS_U, normal @ AXIS_W
    return lambda u, w: (offset - nu * u - nw * w) / normal[1]


plate_top = height(np.array([-.0305, .9995, .0039]), .2298)
floor = height(np.array([-.0127, .9999, -.0068]), .0365)


def block_top(u, w):
    return plate_top(u, w) - PLATE_DROP


M = .003  # texture margin around each picture
Y_RANGE = (-.232, -.022)
# name: outward axis, distance, horizontal axis, range, vertical axis, range, atlas x, y, pixels per unit
FACES = {
    "-w": (2, -1, -BLOCK_W[0], (0, -1), (-BLOCK_U[1], -BLOCK_U[0]), (1, -1), Y_RANGE, 0, 0, PX),
    "+w": (2, 1, BLOCK_W[1], (0, 1), BLOCK_U, (1, -1), Y_RANGE, 2040, 0, PX),
    "+u": (0, 1, BLOCK_U[1], (2, -1), (-BLOCK_W[1], -BLOCK_W[0]), (1, -1), Y_RANGE, 0, 660, PX),
    "-u": (0, -1, -BLOCK_U[0], (2, 1), BLOCK_W, (1, -1), Y_RANGE, 1680, 660, PX),
    "top": (1, 1, None, (0, 1), BLOCK_U, (2, 1), BLOCK_W, 0, 1320, 1300),
    "bottom": (1, -1, None, (0, 1), BLOCK_U, (2, -1), (-BLOCK_W[1], -BLOCK_W[0]), 900, 1320, 1300),
    "strip": (1, 1, None, (0, 1), PLATE_U, (2, 1), (CUT_W - .012, PLATE_W[1]), 1800, 1320, PX),
    # plate edges: here the vertical axis is the height above the block, not y
    "edge": (2, 1, PLATE_W[1], (0, 1), PLATE_U, (1, -1), (-.026, .004), 1800, 1500, PX),
    "end+": (0, 1, PLATE_U[1], (2, -1), (-PLATE_W[1], -CUT_W + .012), (1, -1), (-.026, .004), 3700, 1500, PX),
    "end-": (0, -1, -PLATE_U[0], (2, 1), PLATE_W, (1, -1), (-.026, .004), 1800, 1640, PX),
}


def picture_size(name):
    *_, t, _, v, _, _, px = FACES[name]
    return int(round((t[1] - t[0] + 2 * M) * px)), int(round((v[1] - v[0] + 2 * M) * px))


def to_picture(name, L):
    """Local coordinates -> pixel position inside a face's picture."""
    if name in ("edge", "end+", "end-"):
        L = np.stack([L[..., 0], L[..., 1] - block_top(L[..., 0], L[..., 2]), L[..., 2]], -1)
    _, _, _, (ta, ts), t, (va, vs), v, _, _, px = FACES[name]
    return np.stack([(ts * L[..., ta] - t[0] + M) * px, (vs * L[..., va] - v[0] + M) * px], -1)


def to_uv(name, L):
    *_, x, y, _ = FACES[name]
    return (to_picture(name, L) + [x, y]) / [ATLAS_W, ATLAS_H]


# ---------------------------------------------------------------- texture

def flatten(s, L, name, select, depth):
    """Draw the selected scan faces straight on. Returns the picture and where it is covered."""
    w, h = picture_size(name)
    q = to_picture(name, L) - .5
    img, z = np.zeros((h, w, 3), np.float32), np.full((h, w), -np.inf)
    for f in np.where(select)[0]:
        a, b, c = t = q[s.Fw[f]]
        lo = np.ceil(t.min(0) - .01).astype(int).clip(0)
        hi = np.minimum(np.floor(t.max(0) + .01).astype(int), [w - 1, h - 1])
        d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if (hi < lo).any() or abs(d) < 1e-9:
            continue
        X, Y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        v = ((X - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (Y - a[1])) / d
        r = ((b[0] - a[0]) * (Y - a[1]) - (X - a[0]) * (b[1] - a[1])) / d
        bc = np.stack([1 - v - r, v, r], -1)
        dz = bc @ depth[s.Fw[f]]
        k = (bc >= -.001).all(-1) & (dz > z[Y, X])
        if k.any():
            img[Y[k], X[k]] = sample(s.tex, bc[k] @ s.UV[s.F[f]])
            z[Y[k], X[k]] = dz[k]
    return img, np.isfinite(z)


def blur(img, sigma):
    return nd.gaussian_filter(img, (sigma, sigma, 0)[:img.ndim], mode="nearest")


def fill(img, valid, donor, soft=24, detail=70):
    """Fill the gaps with the donor's detail over colours spread from the valid area."""
    base = np.broadcast_to(img[valid].mean(0), img.shape).astype(np.float32)
    m = valid.astype(np.float32)
    for sigma in (400, 200, 100, detail):
        weight = blur(m, sigma)
        near = np.stack([blur(img[..., c] * m, sigma) for c in range(3)], -1) / np.maximum(weight, 1e-6)[..., None]
        c = np.clip(weight * 4, 0, 1)[..., None]
        base = base * (1 - c) + near * c
    new = base + donor - blur(donor, detail)
    a = np.clip(nd.distance_transform_edt(np.pad(valid, 1))[1:-1, 1:-1] / soft, 0, 1)[..., None]
    a = a * a * (3 - 2 * a)
    return img * a + new * (1 - a)


def fit(img, name):
    w, h = picture_size(name)
    return np.asarray(Image.fromarray(img.clip(0, 255).astype("uint8")).resize((w, h), Image.LANCZOS)).astype(np.float32)


def nearest(img, valid):
    i = nd.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    return img[tuple(i)]


def paint_atlas(s):
    L = local(s.Pw)
    n = s.fn / (np.linalg.norm(s.fn, axis=1, keepdims=True) + 1e-15)
    n = local(n)
    pics, masks = {}, {}

    # marble sides: what the scan really captured
    for name, ragged in (("-w", 8), ("+u", 8), ("-u", 45)):
        axis, sign, dist, (ta, ts), t, _, _, _, _, px = FACES[name]
        off = sign * L[:, axis]
        img, seen = flatten(s, L, name, (sign * n[:, axis] > .6) & (abs(off[s.Fw].mean(1) - dist) < .016), off)
        h, w = seen.shape
        along = (np.arange(w) + .5) / px + t[0] - M
        y = -((np.arange(h) + .5) / px + Y_RANGE[0] - M)
        at = np.zeros((w, 3))
        at[:, ta], at[:, axis] = ts * along, sign * dist
        top, low = block_top(at[:, 0], at[:, 2]), floor(at[:, 0], at[:, 2])
        inside = (y[:, None] < top - .003) & (y[:, None] > low + .012) & (along > t[0] + .008) & (along < t[1] - .008)
        # smeared areas have no grain
        grain = np.sqrt(blur(((img - blur(img, 2)) ** 2).mean(-1), 12))
        ok = seen & (grain > .45)
        ok = nd.binary_opening(nd.binary_closing(np.pad(ok, 40), iterations=12), iterations=14)[40:-40, 40:-40] & seen
        if name == "-w":
            inside &= along < .292  # smeared corner
        valid = inside & (nd.distance_transform_edt(ok | ~inside) > ragged)
        pics[name], masks[name] = img, valid
        print(f"{name} side: {valid.sum() / inside.sum():.0%} real texture")

    for name in ("-w", "+u"):
        img, valid = pics[name], masks[name]
        pics[name] = fill(img, valid, nearest(img, valid)[:, ::-1])
    # third side: gaps take their veins from the opposite side
    pics["-u"] = fill(pics["-u"], masks["-u"], fit(pics["+u"], "-u"))
    # missing side: the opposite side's shading, with its veins turned upside down
    front = fit(pics["-w"], "+w")
    h = len(front)
    r0, r1 = (int((y + M - Y_RANGE[0]) * PX) for y in (-.197, -.046))
    veins = np.pad(front[r0:r1][::-1], ((r0, h - r1), (0, 0), (0, 0)), mode="reflect")
    pics["+w"] = blur(front, 70) + veins - blur(veins, 70)

    # top of the block: only a narrow rim shows around the plate
    off = L[:, 1]
    above = L[:, 1] - block_top(L[:, 0], L[:, 2])
    img, seen = flatten(s, L, "top", (n[:, 1] > .5) & (abs(above[s.Fw]).max(1) < .012), off)
    w, h = picture_size("top")
    px = FACES["top"][-1]
    u = (np.arange(w) + .5) / px + BLOCK_U[0] - M
    ww = (np.arange(h) + .5) / px + BLOCK_W[0] - M
    outside = (u < PLATE_U[0] - .004) | (u > PLATE_U[1] + .006) | (ww[:, None] < PLATE_W[0] - .003)
    valid = seen & outside & (ww[:, None] < .25) & (img.mean(-1) > 25)
    stone = fit(np.concatenate([pics["-w"][120:480]] * 2), "top")
    tone = np.median(img[valid], 0)
    stone = stone - blur(stone, 40) + tone
    k = np.clip(nd.distance_transform_edt(valid) / 3, 0, 1)[..., None]
    pics["top"] = img * k + stone * (1 - k)
    stone = fit(np.concatenate([pics["-w"][120:480], pics["-w"][120:480][::-1]]), "bottom")
    pics["bottom"] = stone - blur(stone, 90) + np.median(stone, (0, 1)) * .8

    # new back strip of the plate: the front strip mirrored, so it keeps its worn golden edge
    plate = (n[:, 1] > .5) & (abs((L[:, 1] - plate_top(L[:, 0], L[:, 2]))[s.Fw]).max(1) < .012)
    own, seen = flatten(s, L, "strip", plate, off)
    mirrored = L * [1, 1, -1]
    mirrored[:, 2] += PLATE_W[1] + PLATE_W[0]
    img, ok = flatten(s, mirrored, "strip", plate, off)
    img = nearest(img, nd.binary_erosion(ok, iterations=2))
    h, w = seen.shape
    dist = (np.arange(h) + .5) / PX - M - .012  # distance behind the cut
    solid_own = nd.binary_erosion(seen, iterations=6) & (dist[:, None] < .006)
    own = nearest(own, solid_own)
    a = np.clip((dist + .002) / .012, 0, 1)[:, None, None]
    tone = nd.gaussian_filter(own, (12, 40, 0)) - nd.gaussian_filter(img, (12, 40, 0))
    tone = tone[int((.012 + M) * PX)][None]  # colour difference at the cut
    fade = np.clip(1 - dist / .03, 0, 1)[:, None, None]
    pics["strip"] = own * (1 - a) + (img + tone * fade) * a

    # its vertical edges, from the front edge
    out = -L[:, 2]
    band = (out[s.Fw].mean(1) > .243) & (out[s.Fw].mean(1) < .262) & (n[:, 2] < -.35) & (above[s.Fw].mean(1) > .002)
    img, ok = flatten(s, L, "edge", band, out)
    rel = .026 + M - (np.arange(len(ok)) + .5) / PX
    warm = blur(img[..., 0] - img[..., 2], 3)
    ok &= (rel[:, None] > .006) & (rel[:, None] < PLATE_DROP - .001) & (warm > 6)
    img = blur(nearest(img, nd.binary_erosion(ok, iterations=2)), .7)
    pics["edge"] = img
    pics["end+"] = img[:, -picture_size("end+")[0]:]
    pics["end-"] = img[:, :picture_size("end-")[0]]

    atlas = np.full((ATLAS_H, ATLAS_W, 3), 25, np.float32)
    for name, pic in pics.items():
        x, y = FACES[name][-3:-1]
        h, w = pic.shape[:2]
        assert x + w <= ATLAS_W and y + h <= ATLAS_H, name
        atlas[y:y + h, x:x + w] = pic
    return atlas


# ---------------------------------------------------------------- geometry

def textured(points, tri, names):
    """Closed solid whose faces are mapped flat onto pictures. UVs +2 mark them as new."""
    points, tri = np.asarray(points, float), np.asarray(tri)
    if (points[tri[:, 0]] * np.cross(points[tri[:, 1]], points[tri[:, 2]])).sum() > 0:
        tri = tri[:, ::-1]  # u, y, w is a left-handed frame, so this is outward in world space
    P, uv = points[tri].reshape(-1, 3), np.zeros((len(tri) * 3, 2))
    for i, t in enumerate(tri):
        uv[3 * i:3 * i + 3] = to_uv(names(points[t]), points[t]) + 2
    _, start, shared = np.unique(tri.ravel(), return_index=True, return_inverse=True)
    src, dst = np.arange(len(P)), start[shared.ravel()]
    k = src != dst
    return solid(np.c_[world(P), uv], src.reshape(-1, 3), (src[k], dst[k]))


def hull(points):
    h = m3.Manifold.hull_points(np.asarray(points, "f8")).to_mesh()
    return np.array(h.vert_properties)[:, :3], np.array(h.tri_verts).astype(int)


def block():
    pts = []
    for u, su in zip(BLOCK_U, (1, -1)):
        for w, sw in zip(BLOCK_W, (1, -1)):
            for surface, sy in ((floor, 1), (block_top, -1)):
                y = surface(u, w)
                pts += [(u, y + sy * BEVEL, w + sw * BEVEL), (u + su * BEVEL, y, w + sw * BEVEL),
                        (u + su * BEVEL, y + sy * BEVEL, w)]
    V, T = hull(pts)

    def names(t):
        c = np.cross(t[1] - t[0], t[2] - t[0])
        out = t.mean(0) - V.mean(0)
        c = c * np.sign(c @ out)
        axis = np.argmax(abs(c) / np.linalg.norm(c) + [.02, 0, .01])
        return {0: ("-u", "+u"), 1: ("bottom", "top"), 2: ("-w", "+w")}[axis][int(c[axis] > 0)]

    return textured(V, T, names)


def slab(u, w, low, high, name="edge"):
    """Box between two heights (numbers or height functions)."""
    f = [(h if callable(h) else (lambda a, b, h=h: h)) for h in (low, high)]
    V, T = hull([(a, g(a, b), b) for a in u for b in w for g in f])
    return textured(V, T, lambda t: name)


def strip(s):
    """New back edge of the plate. Its top starts at the scan's own height along the cut."""
    us = np.linspace(*PLATE_U, 140)
    start = []
    for u in us:
        o = world([np.clip(u, PLATE_U[0] + .008, PLATE_U[1] - .008), .262, CUT_W])
        t, a, b, ok = segment_hits(o, np.array([0, -1., 0]), s.Pw, s.Fw)
        start.append(.262 - t[ok & (a >= 0) & (b >= 0) & (a + b <= 1) & (t > 0)].min() - SINK - plate_top(u, CUT_W))
    start = nd.gaussian_filter1d(np.clip(start, -.008, .006), 1.2, mode="nearest")
    b = .0025
    ws = np.r_[CUT_W - .006, CUT_W, np.linspace(CUT_W, PLATE_W[1] - b, 9)[1:], PLATE_W[1]]
    V = []
    for i, u in enumerate(us):
        for j, w in enumerate(ws):
            f = np.clip((w - CUT_W) / (PLATE_W[1] - CUT_W), 0, 1)
            y = plate_top(u, w) + start[i] * (1 - f * f * (3 - 2 * f))
            V.append((u, y - (.004 if j == 0 else b if j == len(ws) - 1 else 0), w))
        V += [(u, block_top(u, ws[-1]) - .004, ws[-1]), (u, block_top(u, ws[0]) - .004, ws[0])]
    K = len(ws) + 2
    T = []
    for i in range(len(us) - 1):
        for j in range(K):
            a, c = i * K + j, i * K + (j + 1) % K
            T += [(a, c, c + K), (a, c + K, a + K)]
    for e, flip in ((0, 1), ((len(us) - 1) * K, 0)):
        for j in range(1, K - 1):
            t = (e, e + j, e + j + 1)
            T.append(t[::-1] if flip else t)

    def names(t):
        c = np.cross(t[1] - t[0], t[2] - t[0])
        axis = np.argmax(abs(c) / (np.linalg.norm(c) + 1e-15) + [0, .1, 0])
        if axis == 0:
            return "end+" if t[0, 0] > 0 else "end-"
        return "strip" if axis == 1 else "edge"

    return textured(np.array(V), T, names)


def closed_scan(s):
    """The scan as a solid, with its open rim closed by temporary faces."""
    f = s.Fw
    good = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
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
    return solid(props, np.r_[s.F[good], np.array(caps)], (src[k], dst[k]))


def corner_normals(v, f, is_new, angle):
    """One normal per face corner: smooth on the scan, hard edges on the new parts."""
    _, wi = np.unique(np.round(v[:, :3] / 2e-6).astype(int), axis=0, return_inverse=True)
    wi = wi.ravel()[f]
    fn = np.cross(v[f[:, 1], :3] - v[f[:, 0], :3], v[f[:, 2], :3] - v[f[:, 0], :3])
    unit = fn / (np.linalg.norm(fn, axis=1, keepdims=True) + 1e-20)
    N = np.zeros((*f.shape, 3))
    smooth = np.zeros((wi.max() + 1, 3))
    for k in range(3):
        np.add.at(smooth, wi[~is_new, k], fn[~is_new])
    N[~is_new] = smooth[wi[~is_new]]
    ring = {}
    touched = np.zeros(wi.max() + 1, bool)
    touched[wi[is_new]] = True
    for i, k in zip(*np.where(touched[wi])):
        ring.setdefault(wi[i, k], []).append(i)
    limit = np.cos(np.radians(angle))
    for p, faces in ring.items():
        near = unit[faces] @ unit[faces].T > limit
        total = near @ fn[faces]
        for i, t in zip(faces, total):
            N[i, wi[i] == p] = t
    return N / (np.linalg.norm(N, axis=2, keepdims=True) + 1e-20)


def write(s, v, f, is_new, N, source, out, atlas):
    shutil.copytree(source, out, dirs_exist_ok=True)
    save_jpeg(atlas, out / TEXTURE)
    g, blob = s.gltf, b""
    g["bufferViews"], g["accessors"], prims = [], [], []

    def add(data, kind, target, **extra):
        nonlocal blob
        blob += b"\0" * (-len(blob) % 4)
        g["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": data.nbytes, "target": target})
        blob += data.tobytes()
        g["accessors"].append({"bufferView": len(g["bufferViews"]) - 1, "type": kind, **extra,
                               "componentType": 5126 if data.dtype.kind == "f" else 5123})
        return len(g["accessors"]) - 1

    for material, part in enumerate((~is_new, is_new)):
        rows = np.c_[v[f[part]].reshape(-1, 5), N[part].reshape(-1, 3)].astype("<f4")
        rows[:, 3:5] -= 2 * material
        rows, index = np.unique(rows, axis=0, return_inverse=True)
        if len(rows) > 65535:
            raise SystemExit("too many vertices for 16-bit indices")
        pos = rows[:, :3]
        prims.append({"mode": 4, "material": material,
                      "indices": add(index.ravel().astype("<u2"), "SCALAR", 34963, count=index.size),
                      "attributes": {
                          "POSITION": add(pos, "VEC3", 34962, count=len(rows), min=pos.min(0).tolist(), max=pos.max(0).tolist()),
                          "NORMAL": add(rows[:, 5:], "VEC3", 34962, count=len(rows)),
                          "TEXCOORD_0": add(rows[:, 3:5], "VEC2", 34962, count=len(rows))}})
        print(("scan" if not material else "new base") + f": {part.sum()} triangles, {len(rows)} vertices")
    g["meshes"] = [{"primitives": prims}]
    g["images"].append({"mimeType": "image/jpeg", "name": "base_colour", "uri": TEXTURE})
    g["textures"].append({"name": "base_colour", "sampler": 0, "source": len(g["images"]) - 1})
    g["materials"][0]["name"] = "scan"
    g["materials"].append({"name": "base", "pbrMetallicRoughness": {
        "baseColorTexture": {"index": len(g["textures"]) - 1}, "metallicFactor": 0.0}})
    g["buffers"] = [{"byteLength": len(blob), "uri": "poly_geometry.bin"}]
    (out / "poly_geometry.bin").write_bytes(blob)
    (out / "poly.gltf").write_text(json.dumps(g, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scan", type=Path, help="original glTF folder, for its texture")
    ap.add_argument("opened", type=Path, help="glTF folder written by open_gap.py")
    ap.add_argument("out", type=Path, help="output glTF folder")
    args = ap.parse_args()
    atlas = paint_atlas(load_scan(args.scan))

    s = load_scan(args.opened)
    far = 1.0
    cuts = [slab((-far, far), (-far, far), -far, block_top),       # marble, table and everything below
            slab((-far, TRIM_U[0]), (-far, far), .1, .262, "end-"),        # marble rim around the plate
            slab((TRIM_U[1], far), (-far, far), .1, .262),
            slab((-far, far), (-far, TRIM_W), .1, .262),
            slab((-far, far), (CUT_W, far), .1, .262)]             # ragged back edge
    body = closed_scan(s)
    for c in cuts:
        body = body - c
    body = max(body.decompose(), key=lambda m: m.volume())
    # the plate's side is hollow on the left: back it with solid bronze
    core = slab((PLATE_U[0], -.30), (-.246, .26), lambda u, w: block_top(u, w) - .004,
                lambda u, w: plate_top(u, w) - .0115, "end-")
    # sink the body slightly so the parts overlap and fuse
    result = body.translate((0, -SINK, 0)) + block() + strip(s) + core
    parts = result.decompose()
    print("pieces:", len(parts), [round(p.volume(), 6) for p in parts])
    result = max(parts, key=lambda m: m.volume())
    mesh = result.to_mesh()
    v, f = np.array(mesh.vert_properties).astype(float), np.array(mesh.tri_verts).astype(int)
    is_new = (v[f][:, :, 3] > 1.5).all(1)
    _, w = np.unique(np.round(v[:, :3], 7), axis=0, return_inverse=True)
    e = np.sort(np.concatenate([w.ravel()[f][:, p] for p in ([0, 1], [1, 2], [2, 0])]), 1)
    uses = np.unique(e, axis=0, return_counts=True)[1]
    print("watertight solid:", result.status() == m3.Error.NoError, " open edges:", (uses == 1).sum())
    write(s, v, f, is_new, corner_normals(v, f, is_new, 30), args.opened, args.out, atlas)


if __name__ == "__main__":
    main()
