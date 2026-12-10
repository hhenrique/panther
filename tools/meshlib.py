"""Shared helpers: load the scan, find the pale patches, rasterise faces into the texture."""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
from scipy import ndimage as nd, sparse
from scipy.sparse.csgraph import connected_components

W = 4096  # texture size in pixels
BASE = "textures/b53f1d8b52ba8a7115e7cf4f76f290ab.jpg"
NORMAL = "textures/88c7c956b02b923cfcee99da5afadabf.jpg"
OCCLUSION = "textures/996b87d9707fd572a0691e980a6a062e.jpg"
DTYPES = {5123: "<u2", 5126: "<f4"}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}


def read_image(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float32)


def save_jpeg(image, path):
    if isinstance(image, np.ndarray):
        image = Image.fromarray(image.clip(0, 255).round().astype("uint8"))
    image.save(path, quality=96, subsampling=0)


def adjacency(faces, n):
    """Symmetric vertex adjacency matrix and the degree of each vertex."""
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    e = np.concatenate([e, e[:, ::-1]])
    e = e[e[:, 0] != e[:, 1]]
    A = sparse.csr_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (n, n))
    A.data[:] = 1
    return A, np.maximum(np.asarray(A.sum(1)).ravel(), 1)


def normals(V, faces):
    """Unit vertex normals and raw (area-weighted) face normals."""
    fn = np.cross(V[faces[:, 1]] - V[faces[:, 0]], V[faces[:, 2]] - V[faces[:, 0]])
    N = np.zeros((len(V), 3))
    for k in range(3):
        np.add.at(N, faces[:, k], fn)
    return N / (np.linalg.norm(N, axis=1, keepdims=True) + 1e-12), fn


def load_scan(folder):
    """Load a glTF folder.

    P, UV, F are the file's own vertices. UV seams split vertices, so Pw, Fw are the
    same mesh welded by position, and inv maps file vertices to welded ones.
    """
    folder = Path(folder)
    gltf = json.loads((folder / "poly.gltf").read_text())
    blob = (folder / "poly_geometry.bin").read_bytes()

    def accessor(i):
        a = gltf["accessors"][i]
        width = WIDTHS[a["type"]]
        offset = gltf["bufferViews"][a["bufferView"]].get("byteOffset", 0)
        return np.frombuffer(blob, DTYPES[a["componentType"]], a["count"] * width, offset).reshape(-1, width)

    prim = gltf["meshes"][0]["primitives"][0]
    F = accessor(prim["indices"]).reshape(-1, 3).astype(int)
    P = accessor(prim["attributes"]["POSITION"])
    UV = accessor(prim["attributes"]["TEXCOORD_0"])
    inv = np.unique(P, axis=0, return_inverse=True)[1].ravel()
    nw = inv.max() + 1
    Pw = np.zeros((nw, 3))
    Pw[inv] = P
    Fw = inv[F]
    A, deg = adjacency(Fw, nw)
    N, fn = normals(Pw, Fw)
    return SimpleNamespace(folder=folder, gltf=gltf, P=P, UV=UV, F=F, inv=inv, nw=nw, Pw=Pw, Fw=Fw,
                           A=A, deg=deg, N=N, fn=fn, tex=read_image(folder / BASE))


def sample(image, uv):
    """Bilinear texture lookup."""
    xy = uv * W - 0.5
    return np.stack([nd.map_coordinates(image[..., c], [xy[:, 1], xy[:, 0]], order=1, mode="nearest")
                     for c in range(image.shape[2])], 1)


def grow(A, mask, steps):
    for _ in range(steps):
        mask = mask | (A @ mask.astype(float) > 0)
    return mask


def find_pale(scan):
    """Per-vertex colour, the two search regions, and which vertices are greyish.

    Real bronze is warm (red well above blue). The invented fill is neutral grey.
    The regions are hand-measured boxes for this scan, in file units.
    """
    col, count = np.zeros((scan.nw, 3)), np.zeros(scan.nw)
    np.add.at(col, scan.inv, sample(nd.gaussian_filter(scan.tex, (2, 2, 0)), scan.UV))
    np.add.at(count, scan.inv, 1)
    col /= count[:, None]
    light, warm = col.mean(1), col[:, 0] - col[:, 2]
    x, y, z = scan.Pw.T
    jaw = (x < 0) & (x > -.32) & (y > .44) & (y < .62) & (scan.N[:, 1] < .15)
    gap = (x > -.06) & (x < .2) & (y > .24) & (y < .47) & (z > -.17) & (z < .07)
    return col, jaw, gap, (warm < .22 * light) & (light > 26)


def rasterise(F, UV, faces, pad):
    """Texels covered by `faces`, plus `pad` texels of margin.

    Rows are x, y, face, three barycentric weights, and the smallest weight
    (negative in the margin). A texel inside a face beats any margin.
    """
    rows = []
    for f, (a, b, c) in zip(faces, UV[F[faces]] * W - 0.5):
        t = np.array([a, b, c])
        lo = np.floor(t.min(0) - pad).astype(int).clip(0, W - 1)
        hi = np.ceil(t.max(0) + pad).astype(int).clip(0, W - 1)
        X, Y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(d) < 1e-9:
            continue
        v = ((X - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (Y - a[1])) / d
        w = ((b[0] - a[0]) * (Y - a[1]) - (X - a[0]) * (b[1] - a[1])) / d
        u = 1 - v - w
        m = np.minimum(np.minimum(u, v), w)
        k = m * np.sqrt(abs(d)) > -pad
        rows.append(np.stack([X[k], Y[k], np.full(k.sum(), f), u[k], v[k], w[k], m[k]], 1))
    R = np.concatenate(rows)
    R = R[np.argsort(-R[:, 6], kind="stable")]
    return R[np.unique(R[:, 1].astype(int) * W + R[:, 0].astype(int), return_index=True)[1]]


def boundary_loops(faces):
    """Boundary edges of a face set, chained into vertex cycles."""
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    edges = set(map(tuple, e))
    nxt = {}
    for a, b in edges:
        if (b, a) not in edges:
            nxt.setdefault(a, []).append(b)

    def step(a):
        b = nxt[a].pop()
        if not nxt[a]:
            del nxt[a]
        return b

    loops = []
    while nxt:
        start = next(iter(nxt))
        loop, cur = [start], step(start)
        while cur != start and cur in nxt:
            loop.append(cur)
            cur = step(cur)
        loops.append(loop)
    return loops
