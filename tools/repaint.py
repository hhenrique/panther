#!/usr/bin/env python3
"""Step 1: repaint the pale patches. Only the base colour texture changes."""
import argparse
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd, sparse
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve

from meshlib import BASE, W, find_pale, grow, load_scan, rasterise, save_jpeg


def fur_detail(s, patch):
    """Brightness ratio map of real fur from the flank, synthesised so it never repeats."""
    a = np.radians(135)
    h, d = np.array([np.cos(a), 0, -np.sin(a)]), np.array([np.sin(a), 0, np.cos(a)])
    donor = ((s.N @ d > .6) & (s.Pw[:, 1] > .40) & (s.Pw[:, 1] < .62) & (s.Pw @ h > .03) & (s.Pw @ h < .3)
             & ~grow(s.A, patch, 4))
    faces = np.where(donor[s.Fw].all(1))[0]
    R = rasterise(s.F, s.UV, faces, 0)
    fi = R[:, 2].astype(int)
    p = (s.Pw[s.Fw[fi]] * R[:, 3:6][..., None]).sum(1)
    density = np.sqrt(len(R) / (np.linalg.norm(s.fn[faces], axis=1).sum() / 2))  # texels per unit

    # flat picture of the flank, then its best-covered square
    c = s.tex[R[:, 1].astype(int), R[:, 0].astype(int)].mean(1)
    gx, gy = ((p @ h) * density).astype(int), (p[:, 1] * density).astype(int)
    ox, oy = gx.min(), gy.min()
    im = np.zeros((gy.max() - oy + 1, gx.max() - ox + 1))
    k = np.zeros_like(im)
    np.add.at(im, (gy - oy, gx - ox), c)
    np.add.at(k, (gy - oy, gx - ox), 1)
    n = int(min(im.shape) * .36)
    cover, i, j = max(((k[i:i + n, j:j + n] > 0).mean(), i, j)
                      for i in range(0, im.shape[0] - n, 6) for j in range(0, im.shape[1] - n, 6))
    print(f"fur sample: {n} px square, {cover:.0%} covered")
    im, k = im[i:i + n, j:j + n], k[i:i + n, j:j + n]
    near = nd.distance_transform_edt(k == 0, return_distances=False, return_indices=True)
    im = (im / np.maximum(k, 1))[tuple(near)]

    # overlap random crops, keeping the contrast constant
    lr = np.log(im.clip(3))
    lr = nd.gaussian_filter(lr, 1.0) - nd.gaussian_filter(lr, 22, mode="mirror")
    rng, B, G = np.random.default_rng(7), 128, 3400
    win = np.hanning(B + 2)[1:-1]
    win = np.outer(win, win)
    num = np.zeros((G + B, G + B))
    den = np.zeros_like(num)
    for y in range(0, G, B // 2):
        for x in range(0, G, B // 2):
            r, q = rng.integers(0, n - B + 1, 2)
            num[y:y + B, x:x + B] += win * lr[r:r + B, q:q + B]
            den[y:y + B, x:x + B] += win ** 2
    ratio = np.exp((num / np.sqrt(den.clip(1e-6))) * .9).clip(.45, 1.9)[B // 2:G, B // 2:G]
    return ratio, density, h, d


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scan", type=Path, help="original glTF folder")
    ap.add_argument("out", type=Path, help="output glTF folder")
    ap.add_argument("--fur", type=Path, help="also save the fur detail (.npy) for open_gap.py")
    args = ap.parse_args()
    s = load_scan(args.scan)
    A, Pw, N, Fw = s.A, s.Pw, s.N, s.Fw
    col, jaw, gap, grey = find_pale(s)
    gap &= ~((N[:, 1] > .6) & (Pw[:, 1] < .30))  # leave the base plate alone

    # keep the sizeable patches, then grow them past the smeared edges
    patch = np.zeros(s.nw, bool)
    for region, smallest in ((jaw, 12), (gap, 100)):
        q = np.where(region & grey)[0]
        label = connected_components(A[q][:, q])[1]
        size = np.bincount(label)
        print("patches (vertices):", size[size >= smallest])
        patch[q[size[label] >= smallest]] = True
    patch = grow(A, patch, 3) & ~((N[:, 1] > .75) & (Pw[:, 1] < .30))
    limit = grow(A, patch, 2)
    w = patch.astype(float)
    for _ in range(3):
        w = .5 * w + .5 * (A @ w) / s.deg
    w[~limit] = 0
    w = np.clip(w * 1.6 - .3, 0, 1)  # soft edge

    # spread the surrounding bronze colour smoothly across each patch
    trust = ~patch & ~(grey & (jaw | gap))
    inside = np.where(patch | (~trust & grow(A, patch, 6)))[0]
    outside = np.setdiff1d(np.arange(s.nw), inside)
    lap = (sparse.diags(s.deg) - A).tocsr()
    rhs = -lap[inside][:, outside] @ np.log(np.clip(col, 6, 70))[outside]
    base = col.copy()
    base[inside] = np.exp(spsolve(lap[inside][:, inside].tocsc(), rhs))

    ratio, density, h, d = fur_detail(s, patch)
    if args.fur:
        args.fur.parent.mkdir(parents=True, exist_ok=True)
        np.save(args.fur, ratio)

    # paint, without letting the margin spill onto neighbouring faces
    sel = np.where((w[Fw] > 0).any(1))[0]
    R = rasterise(s.F, s.UV, sel, 8)
    occupied = Image.new("L", (W, W))
    draw = ImageDraw.Draw(occupied)
    for t in s.UV[s.F[np.setdiff1d(np.arange(len(s.F)), sel)]] * W - .5:
        draw.polygon([tuple(q) for q in t], fill=1)
    X, Y, fi = R[:, :3].astype(int).T
    keep = (R[:, 6] >= 0) | (np.asarray(occupied)[Y, X] == 0)
    X, Y, fi, bc = X[keep], Y[keep], fi[keep], R[keep, 3:6]
    tri = Fw[fi]
    p = (Pw[tri] * bc[..., None]).sum(1)
    nrm = (N[tri] * bc[..., None]).sum(1)
    alpha = (w[tri] * bc).sum(1).clip(0, 1)[:, None]

    def detail(u, v):
        return nd.map_coordinates(ratio, [v * density + 1650, u * density + 1650], order=1, mode="mirror")

    blend = np.stack([np.abs(nrm @ h), np.abs(nrm)[:, 1], np.abs(nrm @ d)], 1) ** 4
    blend /= blend.sum(1, keepdims=True)
    fur = (blend[:, 0] * detail(p @ d, p[:, 1]) + blend[:, 1] * detail(p[:, 0], p[:, 2])
           + blend[:, 2] * detail(p @ h, p[:, 1]))
    new = (base[tri] * bc[..., None]).sum(1) * fur[:, None]
    tex = s.tex.copy()
    tex[Y, X] = tex[Y, X] * (1 - alpha) + new * alpha

    shutil.copytree(args.scan, args.out, dirs_exist_ok=True)
    save_jpeg(tex, args.out / BASE)
    print(f"repainted {(w > 0).sum()} vertices -> {args.out}")


if __name__ == "__main__":
    main()
